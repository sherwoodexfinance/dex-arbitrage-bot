"""
Logging Module
Structured JSON logging with console output and rotating file logs.
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional
from loguru import logger
from rich.console import Console
from rich.panel import Panel


console = Console()


def setup_logging(config) -> None:
    """Configure loguru logging with file and console handlers."""
    log_path = Path(config.logging.file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    
    logger.remove()
    
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        level=config.logging.level,
        colorize=True,
    )
    
    logger.add(
        str(log_path),
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="DEBUG",
        rotation=f"{config.logging.max_file_size_mb} MB",
        retention=f"{config.logging.backup_count} days",
        compression="gz",
        serialize=False,
    )
    
    logger.add(
        str(log_path).replace('.log', '.json.log'),
        format=lambda record: json.dumps({
            "timestamp": record["time"].isoformat(),
            "level": record["level"].name,
            "message": record["message"],
            "module": record["module"],
            "function": record["function"],
            "line": record["line"],
            "extra": record["extra"],
        }),
        level="DEBUG",
        rotation=f"{config.logging.max_file_size_mb} MB",
        retention=f"{config.logging.backup_count} days",
        compression="gz",
        filter=lambda record: record["level"].name != "TRACE",
    )


def log_trade(
    pair: str,
    buy_dex: str,
    sell_dex: str,
    amount_in: float,
    expected_profit: float,
    actual_profit: Optional[float] = None,
    tx_hash: Optional[str] = None,
    success: bool = True,
    error: Optional[str] = None,
) -> None:
    """Log a trade execution."""
    log_data = {
        "event": "trade",
        "pair": pair,
        "buy_dex": buy_dex,
        "sell_dex": sell_dex,
        "amount_in": amount_in,
        "expected_profit_usd": expected_profit,
        "actual_profit_usd": actual_profit,
        "tx_hash": tx_hash,
        "success": success,
        "error": error,
        "timestamp": datetime.utcnow().isoformat(),
    }
    
    if success:
        logger.bind(**log_data).success(
            f"Trade executed: {pair} | {buy_dex} -> {sell_dex} | "
            f"Profit: ${expected_profit:.2f} | TX: {tx_hash}"
        )
    else:
        logger.bind(**log_data).error(
            f"Trade failed: {pair} | {buy_dex} -> {sell_dex} | Error: {error}"
        )


def log_opportunity(
    pair: str,
    buy_dex: str,
    sell_dex: str,
    price_diff_pct: float,
    potential_profit: float,
    chain: str,
) -> None:
    """Log an arbitrage opportunity."""
    log_data = {
        "event": "opportunity",
        "pair": pair,
        "buy_dex": buy_dex,
        "sell_dex": sell_dex,
        "price_diff_pct": price_diff_pct,
        "potential_profit_usd": potential_profit,
        "chain": chain,
        "timestamp": datetime.utcnow().isoformat(),
    }
    
    logger.bind(**log_data).info(
        f"Opportunity found: {pair} on {chain} | "
        f"Buy: {buy_dex} Sell: {sell_dex} | "
        f"Diff: {price_diff_pct:.2f}% | Profit: ${potential_profit:.2f}"
    )


def log_error_with_context(error: Exception, context: dict) -> None:
    """Log an error with additional context."""
    log_data = {
        "event": "error",
        "error_type": type(error).__name__,
        "error_message": str(error),
        "context": context,
        "timestamp": datetime.utcnow().isoformat(),
    }
    
    logger.bind(**log_data).exception(f"Error: {error}")


def display_startup_banner(config) -> None:
    """Display startup banner with configuration summary."""
    enabled_chains = [name for name, chain in config.chains.items() if chain.enabled]
    
    banner_text = f"""
[bold cyan]ARBITRAGE BOT[/bold cyan]
[dim]Cross-DEX Arbitrage for BASE & BNB Chain[/dim]

[yellow]Configuration:[/yellow]
  • Chains: {', '.join(enabled_chains)}
  • Token Pairs: {len(config.token_pairs)}
  • Min Profit: ${config.trading.min_profit_usd}
  • Trade Size: ${config.trading.min_trade_size_usd} - ${config.trading.max_trade_size_usd}
  • Dry Run: {'[green]Yes[/green]' if config.risk.dry_run else '[red]No - REAL TRADES[/red]'}
  • Max Gas: {config.risk.max_gas_price_gwei} gwei
"""
    
    console.print(Panel(banner_text, border_style="cyan", title="🤖 Starting Bot"))


def display_mainnet_warning() -> None:
    """Display prominent mainnet warning."""
    console.print(Panel(
        "[bold red]⚠️  MAINNET MODE - REAL FUNDS AT RISK  ⚠️[/bold red]\n\n"
        "You are running on mainnet with real funds.\n"
        "Ensure you understand all risks before proceeding.\n\n"
        "[dim]Set DRY_RUN=true in config to simulate trades.[/dim]",
        border_style="red",
        title="⚠️  WARNING",
    ))


class TelegramAlerter:
    """Send alerts via Telegram bot."""
    
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = bool(bot_token and chat_id)
    
    async def send_alert(self, message: str) -> bool:
        """Send a Telegram alert."""
        if not self.enabled:
            return False
        
        import aiohttp
        
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json={
                        "chat_id": self.chat_id,
                        "text": message,
                        "parse_mode": "HTML",
                    }
                ) as response:
                    return response.status == 200
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")
            return False
    
    async def alert_trade(self, pair: str, profit: float, tx_hash: str) -> None:
        """Send trade alert."""
        message = (
            f"🔔 <b>Trade Executed</b>\n\n"
            f"Pair: {pair}\n"
            f"Profit: ${profit:.2f}\n"
            f"TX: <code>{tx_hash}</code>"
        )
        await self.send_alert(message)
    
    async def alert_error(self, error: str, context: str = "") -> None:
        """Send error alert."""
        message = (
            f"🚨 <b>Error Alert</b>\n\n"
            f"Error: {error}\n"
            f"Context: {context}"
        )
        await self.send_alert(message)
    
    async def alert_daily_summary(self, trades: int, profit: float, loss: float) -> None:
        """Send daily summary."""
        message = (
            f"📊 <b>Daily Summary</b>\n\n"
            f"Trades: {trades}\n"
            f"Profit: ${profit:.2f}\n"
            f"Loss: ${loss:.2f}\n"
            f"Net PnL: ${profit - loss:.2f}"
        )
        await self.send_alert(message)
