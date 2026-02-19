"""
Arbitrage Bot Orchestrator
Main bot loop that coordinates pool discovery, scanning, and execution.
"""

import asyncio
import signal
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional, List
from loguru import logger

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import config_manager, BotConfig
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.layout import Layout
from rich.text import Text

from .logger import setup_logging, TelegramAlerter, log_opportunity, log_trade, display_startup_banner
from .wallet import WalletManager, Wallet
from .pool_discovery import PoolDiscovery, LiquidityPool, DEXType
from .scanner import PriceScanner, ArbitrageOpportunity
from .risk import RiskManager, RiskAction, TradeRecord
from .executor import TradeExecutor, TransactionStatus
from .gas_optimizer import GasOptimizer
from .triangular_arb import TriangularScanner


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
    
    def get_uptime(self):
        from datetime import timedelta
        return timedelta(seconds=int((datetime.utcnow() - self.start_time).total_seconds()))
    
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
            min_liquidity_usd=self.config.risk.min_liquidity_usd if hasattr(self.config.risk, 'min_liquidity_usd') else 35000,
            min_trade_size_usd=self.config.risk.min_trade_size_usd if hasattr(self.config.risk, 'min_trade_size_usd') else 100,
            max_trade_size_usd=self.config.risk.max_trade_size_usd if hasattr(self.config.risk, 'max_trade_size_usd') else 10000,
            dry_run=self.config.dry_run,
        )
        
        self.scanners: dict[str, PriceScanner] = {}
        self.executors: dict[str, TradeExecutor] = {}
        self.discoveries: dict[str, PoolDiscovery] = {}
        
        if hasattr(self.config, 'alerts') and self.config.alerts.telegram_enabled:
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
                    gas_multiplier=self.config.execution.gas_multiplier if hasattr(self.config, 'execution') else 1.1,
                    max_gas_price_gwei=self.config.risk.max_gas_price_gwei if hasattr(self.config.risk, 'max_gas_price_gwei') else 50,
                    slippage_tolerance=self.config.execution.slippage_tolerance if hasattr(self.config, 'execution') else 0.005,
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
            
            db_path = str(Path(self.config.data_dir) / f'pools_{chain_name}.db')
            
            discovery = PoolDiscovery(
                w3=wallet.w3,
                chain_id=chain_config.chain_id,
                db_path=db_path,
                min_liquidity_usd=35000,
            )
            self.discoveries[chain_name] = discovery
            
            self.scanners[chain_name] = PriceScanner(
                w3=wallet.w3,
                chain_name=chain_name,
                chain_id=chain_config.chain_id,
                native_token=chain_config.native_symbol,
            )
    
    async def run(self) -> None:
        """Main bot loop."""
        self._running = True
        
        logger.info("Starting arbitrage bot...")
        
        try:
            if len(self.scanners) == 0:
                logger.error("No scanners initialized. Check configuration.")
                return
            
            # Discover pools first
            for chain_name, discovery in self.discoveries.items():
                logger.info(f"Discovering pools on {chain_name}...")
                pools = await discovery.discover_all_pools()
                logger.info(f"Found {len(pools)} pools on {chain_name}")
            
            scanner_tasks = [
                asyncio.create_task(
                    self._scan_chain(chain_name, scanner)
                )
                for chain_name, scanner in self.scanners.items()
            ]
            
            self._tasks = scanner_tasks
            
            while self._running and not self._shutdown_requested:
                await asyncio.sleep(1)
                
                should_halt, reason = self.risk_manager.should_halt_trading()
                if should_halt:
                    logger.error(f"Bot halted: {reason}")
                    await asyncio.sleep(60)
            
        except Exception as e:
            logger.exception(f"Bot error: {e}")
        finally:
            await self.shutdown()
    
    async def _scan_chain(self, chain_name: str, scanner: PriceScanner) -> None:
        """Scan a single chain for opportunities."""
        logger.info(f"Starting scanner for {chain_name}")
        
        discovery = self.discoveries.get(chain_name)
        if not discovery:
            logger.error(f"No discovery for {chain_name}")
            return
        
        while self._running and not self._shutdown_requested:
            try:
                should_halt, _ = self.risk_manager.should_halt_trading()
                if should_halt:
                    await asyncio.sleep(10)
                    continue
                
                # Get pools from discovery
                pools = await discovery.get_pools_for_pair(
                    token0="",
                    token1=""
                )
                
                if not pools:
                    logger.debug(f"No pools found for {chain_name}")
                    await asyncio.sleep(10)
                    continue
                
                # Scan for opportunities
                opportunities = await scanner.scan_pools(
                    pools=pools,
                    trade_amount_usd=1000,
                    min_profit_usd=5,
                )
                
                for opp in opportunities:
                    self.stats.add_opportunity(opp.pair_symbol)
                    
                    await self._process_opportunity(opp, chain_name)
                
                await asyncio.sleep(5)
                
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
        
        scanner = self.scanners.get(chain_name)
        gas_price = await scanner.get_gas_price() if scanner else 0
        gas_gwei = gas_price / 1e9
        
        risk_check = await self.risk_manager.validate_trade(
            pair_key=opportunity.pair_symbol,
            amount_usd=opportunity.net_profit_usd,
            gross_profit_usd=opportunity.net_profit_usd,
            gas_price_gwei=Decimal(str(gas_gwei)),
            gas_estimate=300000,
            pool1_liquidity=Decimal(str(opportunity.buy_pool.liquidity_usd if hasattr(opportunity.buy_pool, 'liquidity_usd') else 100000)),
            pool2_liquidity=Decimal(str(opportunity.sell_pool.liquidity_usd if hasattr(opportunity.sell_pool, 'liquidity_usd') else 100000)),
            portfolio_value_usd=Decimal(str(balance_usd)),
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
            amount_in_usd=float(opportunity.amount_in if hasattr(opportunity, 'amount_in') else 0),
            expected_profit_usd=float(opportunity.net_profit_usd),
            actual_profit_usd=float(tx_result.actual_profit) if tx_result.actual_profit else None,
            success=tx_result.status == TransactionStatus.SUCCESS,
            tx_hash=tx_result.tx_hash,
            gas_cost_usd=0.0,
        )
        
        if tx_result.gas_used and tx_result.gas_price:
            gas_cost_eth = (tx_result.gas_used * tx_result.gas_price) / 1e18
            trade_record.gas_cost_usd = float(gas_cost_eth * 3500)
        
        self.risk_manager.record_trade(
            pair=trade_record.pair,
            dex1=trade_record.buy_dex,
            dex2=trade_record.sell_dex,
            amount_usd=Decimal(str(trade_record.amount_in_usd)),
            profit_usd=Decimal(str(trade_record.actual_profit_usd or 0)),
            gas_cost_usd=Decimal(str(trade_record.gas_cost_usd)),
            status="success" if trade_record.success else "failed",
        )
        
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
        
        if self.alerter:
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
        
        summary_table.add_row("Uptime", str(self.stats.get_uptime()))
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
