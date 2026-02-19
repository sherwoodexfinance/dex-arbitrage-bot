"""
Arbitrage Bot Orchestrator
Main bot loop that coordinates all components.
"""

import asyncio
import signal
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from decimal import Decimal

from loguru import logger
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.layout import Layout
from rich.text import Text

from ..config import config_manager, BotConfig
from .logger import setup_logging, TelegramAlerter, log_opportunity, log_trade
from .wallet import WalletManager
from .pool_discovery import PoolDiscovery, PoolCache
from .scanner import PriceScanner, ArbitrageOpportunity
from .risk import RiskManager, RiskAction, TradeRecord
from .executor import TradeExecutor, TransactionStatus


console = Console()


class BotStats:
    """Tracks bot statistics."""
    
    def __init__(self):
        self.start_time: datetime = datetime.utcnow()
        self.blocks_processed: int = 0
        self.opportunities_found: int = 0
        self.trades_executed: int = 0
        self.trades_successful: int = 0
        self.total_profit_usd: Decimal = Decimal('0')
        self.total_gas_spent_usd: Decimal = Decimal('0')
        self.errors_count: int = 0
        
        self._opportunities_by_pair: dict[str, int] = {}
        self._profit_by_chain: dict[str, Decimal] = {}
    
    def add_opportunity(self, pair: str) -> None:
        self.opportunities_found += 1
        self._opportunities_by_pair[pair] = self._opportunities_by_pair.get(pair, 0) + 1
    
    def add_trade(self, profit_usd: Decimal, gas_usd: Decimal, success: bool, chain: str) -> None:
        self.trades_executed += 1
        if success:
            self.trades_successful += 1
            self.total_profit_usd += profit_usd
        self.total_gas_spent_usd += gas_usd
        self._profit_by_chain[chain] = self._profit_by_chain.get(chain, Decimal('0')) + profit_usd
    
    def get_uptime(self) -> timedelta:
        return datetime.utcnow() - self.start_time
    
    def get_success_rate(self) -> float:
        if self.trades_executed == 0:
            return 0.0
        return (self.trades_successful / self.trades_executed) * 100


class ArbitrageBot:
    """Main arbitrage bot orchestrator."""
    
    def __init__(self, config_path: Optional[str] = None):
        self.config = config_manager.load_config(config_path)
        
        self._running = False
        self._shutdown_requested = False
        self._tasks: list[asyncio.Task] = []
        
        self._setup_components()
        self._setup_signal_handlers()
    
    def _setup_components(self) -> None:
        """Initialize all bot components."""
        self.stats = BotStats()
        
        self.wallet_manager = WalletManager()
        
        self.risk_manager = RiskManager(
            db_path=str(Path(self.config.data_dir) / 'risk.db'),
            min_trade_size_usd=self.config.risk.min_trade_size_usd,
            max_trade_size_usd=self.config.risk.max_trade_size_usd,
            max_wallet_usage_pct=self.config.risk.max_wallet_usage_pct,
            max_daily_loss_usd=self.config.risk.max_daily_loss_usd,
            max_loss_per_trade_pct=self.config.risk.max_loss_per_trade_pct,
            max_gas_price_gwei=self.config.risk.max_gas_price_gwei,
            max_trades_per_pair_hour=self.config.risk.max_trades_per_pair_hour,
            trade_cooldown_seconds=self.config.risk.trade_cooldown_seconds,
            max_consecutive_failures=self.config.risk.max_consecutive_failures,
            dry_run=self.config.dry_run,
        )
        
        self.scanners: dict[str, PriceScanner] = {}
        self.executors: dict[str, TradeExecutor] = {}
        self.pool_caches: dict[str, PoolCache] = {}
        
        if self.config.alerts.telegram_enabled:
            self.alerter = TelegramAlerter(
                bot_token=self.config.alerts.telegram_bot_token,
                chat_id=self.config.alerts.telegram_chat_id,
            )
        else:
            self.alerter = None
    
    def _setup_signal_handlers(self) -> None:
        """Setup graceful shutdown handlers."""
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame) -> None:
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, initiating graceful shutdown...")
        self._shutdown_requested = True
    
    async def initialize(self) -> None:
        """Initialize bot components."""
        setup_logging(self.config)
        
        logger.info("=" * 60)
        logger.info("ARBITRAGE BOT INITIALIZING")
        logger.info("=" * 60)
        
        if self.config.dry_run:
            logger.warning("🧪 DRY-RUN MODE ENABLED - No real trades will be executed")
        
        if self.config.mainnet_warning and not self.config.dry_run:
            logger.warning("⚠️  MAINNET MODE - Real funds at risk!")
        
        await self._initialize_wallets()
        await self._initialize_scanners()
        
        logger.info("Bot initialization complete")
    
    async def _initialize_wallets(self) -> None:
        """Initialize wallets for all enabled chains."""
        for chain_name, chain_config in self.config.chains.items():
            if not chain_config.enabled:
                continue
            
            logger.info(f"Initializing wallet for {chain_name}...")
            
            try:
                wallet = await self.wallet_manager.initialize_wallet(
                    chain_name=chain_name,
                    chain_config=chain_config,
                    private_key=self.config.private_key,
                    keystore_path=self.config.keystore_path,
                    password=self.config.keystore_password,
                )
                
                balance = await wallet.get_native_balance()
                logger.info(
                    f"Wallet ready for {chain_name}: {wallet.address} | "
                    f"Balance: {balance:.4f} {chain_config.native_symbol}"
                )
                
                self.executors[chain_name] = TradeExecutor(
                    w3=wallet.w3,
                    wallet=wallet,
                    chain_id=chain_config.chain_id,
                    chain_name=chain_name,
                    gas_multiplier=self.config.execution.gas_multiplier,
                    max_gas_price_gwei=self.config.risk.max_gas_price_gwei,
                    slippage_tolerance=self.config.execution.slippage_tolerance,
                    dry_run=self.config.dry_run,
                )
                
            except Exception as e:
                logger.error(f"Failed to initialize wallet for {chain_name}: {e}")
                raise
    
    async def _initialize_scanners(self) -> None:
        """Initialize price scanners for all enabled chains."""
        for chain_name, chain_config in self.config.chains.items():
            if not chain_config.enabled:
                continue
            
            logger.info(f"Initializing scanner for {chain_name}...")
            
            wallet = self.wallet_manager.get_wallet(chain_name)
            
            pool_cache = PoolCache(
                db_path=str(Path(self.config.data_dir) / f'pools_{chain_name}.db')
            )
            self.pool_caches[chain_name] = pool_cache
            
            discovery = PoolDiscovery(
                w3=wallet.w3,
                chain_name=chain_name,
                dex_configs=config_manager.get_enabled_dexes(chain_name),
                pool_cache=pool_cache,
            )
            
            self.scanners[chain_name] = PriceScanner(
                w3=wallet.w3,
                chain_name=chain_name,
                dex_configs=config_manager.get_enabled_dexes(chain_name),
                pool_cache=pool_cache,
                discovery=discovery,
                min_profit_usd=self.config.arbitrage.min_profit_usd,
                min_profit_pct=self.config.arbitrage.min_profit_pct,
                max_trade_size_usd=self.config.risk.max_trade_size_usd,
                poll_interval_seconds=self.config.scanner.poll_interval_seconds,
            )
    
    async def run(self) -> None:
        """Main bot loop."""
        self._running = True
        
        logger.info("Starting arbitrage bot...")
        
        try:
            if len(self.scanners) == 0:
                logger.error("No scanners initialized. Check configuration.")
                return
            
            for chain_name, scanner in self.scanners.items():
                await scanner.discover_pools(self.config.token_pairs)
            
            scanner_tasks = [
                asyncio.create_task(
                    self._scan_chain(chain_name, scanner)
                )
                for chain_name, scanner in self.scanners.items()
            ]
            
            dashboard_task = asyncio.create_task(self._run_dashboard())
            
            self._tasks = scanner_tasks + [dashboard_task]
            
            while self._running and not self._shutdown_requested:
                await asyncio.sleep(1)
                
                if self.risk_manager.is_halted():
                    logger.error(f"Bot halted: {self.risk_manager.get_halt_reason()}")
                    await asyncio.sleep(60)
            
        except Exception as e:
            logger.exception(f"Bot error: {e}")
        finally:
            await self.shutdown()
    
    async def _scan_chain(self, chain_name: str, scanner: PriceScanner) -> None:
        """Scan a single chain for opportunities."""
        logger.info(f"Starting scanner for {chain_name}")
        
        while self._running and not self._shutdown_requested:
            try:
                if self.risk_manager.is_halted():
                    await asyncio.sleep(10)
                    continue
                
                opportunities = await scanner.scan_for_opportunities(
                    token_pairs=self.config.token_pairs
                )
                
                for opp in opportunities:
                    self.stats.add_opportunity(opp.pair_symbol)
                    
                    await self._process_opportunity(opp, chain_name)
                
                await asyncio.sleep(scanner.poll_interval_seconds)
                
            except Exception as e:
                logger.error(f"Scanner error on {chain_name}: {e}")
                self.stats.errors_count += 1
                await asyncio.sleep(5)
    
    async def _process_opportunity(
        self,
        opportunity: ArbitrageOpportunity,
        chain_name: str,
    ) -> None:
        """Process and potentially execute an arbitrage opportunity."""
        log_opportunity(
            pair=opportunity.pair_symbol,
            buy_dex=opportunity.buy_dex,
            sell_dex=opportunity.sell_dex,
            spread_pct=opportunity.price_diff_pct,
            profit_usd=opportunity.net_profit_usd,
        )
        
        wallet = self.wallet_manager.get_wallet(chain_name)
        balance_usd = await self._get_wallet_balance_usd(wallet, chain_name)
        
        gas_price = await scanner.get_gas_price() if (scanner := self.scanners.get(chain_name)) else 0
        gas_gwei = gas_price / 1e9
        
        risk_check = self.risk_manager.check_trade(
            pair=opportunity.pair_symbol,
            amount_usd=opportunity.amount_in_usd,
            expected_profit_usd=opportunity.net_profit_usd,
            current_gas_gwei=gas_gwei,
            wallet_balance_usd=balance_usd,
        )
        
        if risk_check.action == RiskAction.BLOCK:
            logger.warning(f"Trade blocked: {risk_check.reason}")
            return
        elif risk_check.action == RiskAction.WARN:
            logger.warning(f"Trade warning: {risk_check.reason}")
        
        executor = self.executors.get(chain_name)
        if not executor:
            logger.error(f"No executor for chain: {chain_name}")
            return
        
        tx_result = await executor.execute_arbitrage(opportunity)
        
        trade_record = TradeRecord(
            timestamp=datetime.utcnow(),
            pair=opportunity.pair_symbol,
            buy_dex=opportunity.buy_dex,
            sell_dex=opportunity.sell_dex,
            amount_in_usd=opportunity.amount_in_usd,
            expected_profit_usd=opportunity.net_profit_usd,
            actual_profit_usd=float(tx_result.actual_profit) if tx_result.actual_profit else None,
            success=tx_result.status == TransactionStatus.SUCCESS,
            tx_hash=tx_result.tx_hash,
            gas_cost_usd=0.0,
        )
        
        if tx_result.gas_used and tx_result.gas_price:
            gas_cost_eth = (tx_result.gas_used * tx_result.gas_price) / 1e18
            trade_record.gas_cost_usd = float(gas_cost_eth * 3500)
        
        self.risk_manager.record_trade(trade_record, chain_name)
        
        self.stats.add_trade(
            profit_usd=tx_result.actual_profit or Decimal('0'),
            gas_usd=Decimal(str(trade_record.gas_cost_usd)),
            success=trade_record.success,
            chain=chain_name,
        )
        
        log_trade(
            pair=opportunity.pair_symbol,
            buy_dex=opportunity.buy_dex,
            sell_dex=opportunity.sell_dex,
            profit_usd=float(tx_result.actual_profit or 0),
            tx_hash=tx_result.tx_hash,
            status=tx_result.status.value,
        )
        
        if self.alerter and self.config.alerts.alert_on_trade:
            await self.alerter.send_alert(
                f"🔄 Trade: {opportunity.pair_symbol}\n"
                f"Buy: {opportunity.buy_dex} | Sell: {opportunity.sell_dex}\n"
                f"Profit: ${float(tx_result.actual_profit or 0):.2f}\n"
                f"TX: {tx_result.tx_hash}"
            )
    
    async def _get_wallet_balance_usd(self, wallet, chain_name: str) -> float:
        """Get wallet balance in USD."""
        try:
            native_balance = await wallet.get_native_balance()
            native_prices = {'ETH': 3500, 'BNB': 600, 'MATIC': 1}
            
            chain_config = self.config.chains.get(chain_name)
            symbol = chain_config.native_symbol if chain_config else 'ETH'
            
            price = native_prices.get(symbol, 100)
            return float(native_balance) * price
        except Exception as e:
            logger.error(f"Error getting balance: {e}")
            return 0.0
    
    async def _run_dashboard(self) -> None:
        """Run the live dashboard."""
        while self._running and not self._shutdown_requested:
            try:
                self._render_dashboard()
                await asyncio.sleep(2)
            except Exception as e:
                logger.error(f"Dashboard error: {e}")
                await asyncio.sleep(5)
    
    def _render_dashboard(self) -> None:
        """Render the dashboard."""
        console.clear()
        
        layout = Layout()
        layout.split(
            Layout(name="header", size=3),
            Layout(name="body", ratio=1),
            Layout(name="footer", size=2),
        )
        
        header_text = Text()
        header_text.append("ARBITRAGE BOT", style="bold cyan")
        if self.config.dry_run:
            header_text.append(" [DRY-RUN]", style="bold yellow")
        header_text.append(f" | Uptime: {str(self.stats.get_uptime()).split('.')[0]}")
        
        layout["header"].update(Panel(header_text, style="bold white"))
        
        body_table = Table(show_header=True, header_style="bold magenta")
        body_table.add_column("Chain", style="cyan")
        body_table.add_column("Status", style="green")
        body_table.add_column("Opportunities", justify="right")
        body_table.add_column("Trades", justify="right")
        body_table.add_column("Profit", justify="right")
        
        for chain_name in self.scanners.keys():
            status = "🟢 Running" if not self._shutdown_requested else "🔴 Stopped"
            opps = self.stats._opportunities_by_pair.get(chain_name, 0)
            trades = self.stats.trades_executed
            
            body_table.add_row(
                chain_name.upper(),
                status,
                str(opps),
                str(trades),
                f"${float(self.stats.total_profit_usd):.2f}",
            )
        
        layout["body"].update(body_table)
        
        risk_status = "🛑 HALTED" if self.risk_manager.is_halted() else "✅ OK"
        daily_stats = self.risk_manager.get_daily_stats()
        
        footer_text = (
            f"Risk: {risk_status} | "
            f"Daily PnL: ${daily_stats['net_pnl']:.2f} | "
            f"Trades: {daily_stats['trades']} | "
            f"Errors: {self.stats.errors_count}"
        )
        
        layout["footer"].update(Panel(footer_text, style="bold white"))
        
        console.print(layout)
    
    async def shutdown(self) -> None:
        """Gracefully shutdown the bot."""
        logger.info("Shutting down arbitrage bot...")
        self._running = False
        
        for task in self._tasks:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        
        logger.info("Bot shutdown complete")
        
        self._print_summary()
    
    def _print_summary(self) -> None:
        """Print session summary."""
        console.print("\n")
        console.print(Panel.fit(
            "[bold cyan]SESSION SUMMARY[/bold cyan]",
            style="bold white",
        ))
        
        summary_table = Table(show_header=False)
        summary_table.add_column("Metric", style="cyan")
        summary_table.add_column("Value", style="green", justify="right")
        
        summary_table.add_row("Uptime", str(self.stats.get_uptime()).split('.')[0])
        summary_table.add_row("Opportunities Found", str(self.stats.opportunities_found))
        summary_table.add_row("Trades Executed", str(self.stats.trades_executed))
        summary_table.add_row("Successful Trades", str(self.stats.trades_successful))
        summary_table.add_row("Success Rate", f"{self.stats.get_success_rate():.1f}%")
        summary_table.add_row("Total Profit", f"${float(self.stats.total_profit_usd):.2f}")
        summary_table.add_row("Total Gas Spent", f"${float(self.stats.total_gas_spent_usd):.2f}")
        summary_table.add_row("Net PnL", f"${float(self.stats.total_profit_usd - self.stats.total_gas_spent_usd):.2f}")
        
        console.print(summary_table)


async def run_bot(config_path: Optional[str] = None) -> None:
    """Entry point to run the bot."""
    bot = ArbitrageBot(config_path)
    await bot.initialize()
    await bot.run()
