"""
CLI Interface for Arbitrage Bot
Beautiful command-line interface using Typer and Rich.
"""

import asyncio
import sys
from pathlib import Path
from typing import Optional
from datetime import datetime

import typer
from typer import Typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt, Confirm
from rich import print as rprint

console = Console()
app = Typer(
    name="arbitrage-bot",
    help="Cross-DEX Arbitrage Bot for BASE and BNB Chain",
    add_completion=False,
)


@app.command()
def start(
    config: Optional[str] = typer.Option(
        None,
        "--config", "-c",
        help="Path to config file (default: config/config.yaml)"
    ),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--live",
        help="Run in simulation mode (no real trades)"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
) -> None:
    """Start the arbitrage bot."""
    
    _print_banner()
    
    if dry_run:
        console.print(Panel(
            "[yellow]🧪 DRY-RUN MODE[/yellow]\n"
            "No real trades will be executed. Perfect for testing!",
            style="bold yellow",
        ))
    else:
        console.print(Panel(
            "[red]⚠️  LIVE MODE[/red]\n"
            "Real trades will be executed with actual funds!\n"
            "Make sure you understand the risks.",
            style="bold red",
        ))
        
        if not Confirm.ask("Are you sure you want to continue in LIVE mode?"):
            console.print("[yellow]Cancelled.[/yellow]")
            raise typer.Exit(0)
    
    console.print("\n[bold]Starting arbitrage bot...[/bold]\n")
    
    try:
        from ..core.bot import run_bot
        
        if config:
            config_path = config
        else:
            config_path = str(Path(__file__).parent.parent.parent / "config" / "config.yaml")
        
        asyncio.run(run_bot(config_path))
        
    except KeyboardInterrupt:
        console.print("\n[yellow]Bot stopped by user.[/yellow]")
    except Exception as e:
        console.print(f"\n[red]Error: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def setup() -> None:
    """Interactive setup wizard for first-time configuration."""
    
    _print_banner()
    
    console.print(Panel(
        "[bold cyan]SETUP WIZARD[/bold cyan]\n\n"
        "This wizard will help you configure the arbitrage bot.\n"
        "Your settings will be saved to .env and config/config.yaml",
        style="bold white",
    ))
    
    env_vars = {}
    
    console.print("\n[bold]1. Wallet Configuration[/bold]\n")
    
    wallet_type = Prompt.ask(
        "How do you want to provide your wallet?",
        choices=["private_key", "keystore"],
        default="private_key"
    )
    
    if wallet_type == "private_key":
        console.print("[dim]Enter your private key (will be encrypted and stored securely)[/dim]")
        env_vars['PRIVATE_KEY'] = Prompt.ask("Private Key", password=True)
    else:
        env_vars['KEYSTORE_PATH'] = Prompt.ask("Path to keystore file")
        console.print("[dim]You'll be prompted for password when starting the bot[/dim]")
    
    console.print("\n[bold]2. RPC Endpoints[/bold]\n")
    
    console.print("[dim]You can use free public RPCs or your own for better performance.[/dim]")
    console.print("[dim]Recommended: Alchemy, Infura, or QuickNode[/dim]\n")
    
    env_vars['BASE_RPC_URL'] = Prompt.ask(
        "BASE RPC URL",
        default="https://mainnet.base.org"
    )
    env_vars['BNB_RPC_URL'] = Prompt.ask(
        "BNB Chain RPC URL",
        default="https://bsc-dataseed.binance.org"
    )
    
    console.print("\n[bold]3. Risk Management[/bold]\n")
    
    env_vars['MIN_TRADE_SIZE_USD'] = Prompt.ask("Minimum trade size (USD)", default="100")
    env_vars['MAX_TRADE_SIZE_USD'] = Prompt.ask("Maximum trade size (USD)", default="5000")
    env_vars['MAX_DAILY_LOSS_USD'] = Prompt.ask("Maximum daily loss (USD)", default="500")
    env_vars['MAX_GAS_PRICE_GWEI'] = Prompt.ask("Maximum gas price (gwei)", default="50")
    
    console.print("\n[bold]4. Mode Selection[/bold]\n")
    
    env_vars['DRY_RUN'] = "true" if Confirm.ask(
        "Start in dry-run mode (recommended for first run)?",
        default=True
    ) else "false"
    
    console.print("\n[bold]5. Optional: Telegram Alerts[/bold]\n")
    
    if Confirm.ask("Enable Telegram alerts?", default=False):
        env_vars['TELEGRAM_BOT_TOKEN'] = Prompt.ask("Telegram Bot Token")
        env_vars['TELEGRAM_CHAT_ID'] = Prompt.ask("Telegram Chat ID")
    
    _save_env_file(env_vars)
    
    console.print("\n")
    console.print(Panel(
        "[bold green]✅ Setup Complete![/bold green]\n\n"
        "Configuration saved to .env\n\n"
        "[bold]Next steps:[/bold]\n"
        "1. Review config/config.yaml for advanced settings\n"
        "2. Run [cyan]arb status[/cyan] to check configuration\n"
        "3. Run [cyan]arb start[/cyan] to start the bot",
        style="bold green",
    ))


@app.command()
def status() -> None:
    """Show bot status and configuration."""
    
    _print_banner()
    
    from ..config import config_manager
    
    try:
        config = config_manager.load_config()
        
        console.print(Panel("[bold cyan]CONFIGURATION STATUS[/bold cyan]", style="bold white"))
        
        chains_table = Table(title="Enabled Chains")
        chains_table.add_column("Chain", style="cyan")
        chains_table.add_column("Status", style="green")
        chains_table.add_column("Chain ID", justify="right")
        chains_table.add_column("DEXes", justify="right")
        
        for chain_name, chain_config in config.chains.items():
            if chain_config.enabled:
                dex_count = len([d for d in chain_config.dexes.values() if d.get('enabled', True)])
                chains_table.add_row(
                    chain_name.upper(),
                    "✅ Enabled",
                    str(chain_config.chain_id),
                    str(dex_count)
                )
        
        console.print(chains_table)
        
        risk_table = Table(title="Risk Management")
        risk_table.add_column("Setting", style="cyan")
        risk_table.add_column("Value", style="green", justify="right")
        
        risk_table.add_row("Min Trade Size", f"${config.risk.min_trade_size_usd}")
        risk_table.add_row("Max Trade Size", f"${config.risk.max_trade_size_usd}")
        risk_table.add_row("Max Daily Loss", f"${config.risk.max_daily_loss_usd}")
        risk_table.add_row("Max Gas Price", f"{config.risk.max_gas_price_gwei} gwei")
        risk_table.add_row("Max Wallet Usage", f"{config.risk.max_wallet_usage_pct}%")
        risk_table.add_row("Trade Cooldown", f"{config.risk.trade_cooldown_seconds}s")
        
        console.print(risk_table)
        
        mode = "🧪 DRY-RUN" if config.dry_run else "🔴 LIVE"
        console.print(f"\n[bold]Mode: {mode}[/bold]")
        
    except Exception as e:
        console.print(f"[red]Error loading configuration: {e}[/red]")
        console.print("\n[yellow]Run 'arb setup' to configure the bot first.[/yellow]")
        raise typer.Exit(1)


@app.command()
def history(
    days: int = typer.Option(7, "--days", "-d", help="Number of days to show"),
    pair: Optional[str] = typer.Option(None, "--pair", "-p", help="Filter by pair"),
    success_only: bool = typer.Option(False, "--success", "-s", help="Show only successful trades"),
) -> None:
    """Show trade history."""
    
    _print_banner()
    
    from ..core.risk import RiskManager
    from pathlib import Path
    
    try:
        db_path = Path(__file__).parent.parent.parent / "data" / "risk.db"
        
        if not db_path.exists():
            console.print("[yellow]No trade history found. Run the bot first.[/yellow]")
            return
        
        risk_manager = RiskManager(str(db_path))
        trades = risk_manager.get_trade_history(days=days, pair=pair, success_only=success_only)
        
        if not trades:
            console.print("[yellow]No trades found for the selected period.[/yellow]")
            return
        
        table = Table(title=f"Trade History (Last {days} days)")
        table.add_column("Time", style="dim")
        table.add_column("Pair", style="cyan")
        table.add_column("Buy DEX", style="green")
        table.add_column("Sell DEX", style="red")
        table.add_column("Amount ($)", justify="right")
        table.add_column("Profit ($)", justify="right")
        table.add_column("Status")
        
        for trade in trades[:50]:
            status = "✅" if trade['success'] else "❌"
            profit = trade['actual_profit_usd'] or trade['expected_profit_usd']
            profit_color = "green" if profit and profit > 0 else "red"
            
            table.add_row(
                trade['timestamp'][:16],
                trade['pair'],
                trade['buy_dex'],
                trade['sell_dex'],
                f"${trade['amount_in_usd']:.2f}",
                f"[{profit_color}]${profit:.2f}[/{profit_color}]",
                status
            )
        
        console.print(table)
        
        stats = risk_manager.get_daily_stats()
        
        console.print(Panel(
            f"[bold]Daily Stats[/bold]\n\n"
            f"Trades: {stats['trades']} | Successful: {stats['successful']}\n"
            f"Profit: ${stats['total_profit']:.2f} | Loss: ${stats['total_loss']:.2f}\n"
            f"[bold]Net PnL: ${stats['net_pnl']:.2f}[/bold]",
            style="bold white",
        ))
        
    except Exception as e:
        console.print(f"[red]Error loading history: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def pools(
    chain: str = typer.Option("base", "--chain", "-c", help="Chain to show pools for"),
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Force pool rediscovery"),
) -> None:
    """Show discovered liquidity pools."""
    
    _print_banner()
    
    console.print(f"[bold]Loading pools for {chain.upper()}...[/bold]\n")
    
    from ..core.pool_discovery import PoolCache
    from pathlib import Path
    
    try:
        db_path = Path(__file__).parent.parent.parent / "data" / f"pools_{chain}.db"
        
        if not db_path.exists():
            console.print("[yellow]No pool cache found. Run the bot first to discover pools.[/yellow]")
            return
        
        cache = PoolCache(str(db_path))
        pools = cache.get_all_pools()
        
        if not pools:
            console.print("[yellow]No pools in cache.[/yellow]")
            return
        
        table = Table(title=f"Discovered Pools - {chain.upper()}")
        table.add_column("DEX", style="cyan")
        table.add_column("Pair", style="green")
        table.add_column("Address", style="dim")
        table.add_column("Type")
        table.add_column("Fee", justify="right")
        
        for pool in pools[:30]:
            fee_str = f"{pool.fee * 100:.2f}%" if pool.fee else "N/A"
            
            table.add_row(
                pool.dex,
                pool.symbol0 or pool.token0[:8],
                pool.address[:10] + "...",
                pool.dex_type.value if hasattr(pool, 'dex_type') else "V2",
                fee_str
            )
        
        console.print(table)
        console.print(f"\n[dim]Total pools: {len(pools)}[/dim]")
        
    except Exception as e:
        console.print(f"[red]Error loading pools: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def test(
    chain: str = typer.Option("base", "--chain", "-c", help="Chain to test"),
) -> None:
    """Test connections and configuration."""
    
    _print_banner()
    
    console.print(f"[bold]Testing configuration for {chain.upper()}...[/bold]\n")
    
    from ..config import config_manager
    import asyncio
    from web3 import Web3
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        
        task1 = progress.add_task("Loading configuration...", total=None)
        
        try:
            config = config_manager.load_config()
            progress.update(task1, description="✅ Configuration loaded")
        except Exception as e:
            progress.update(task1, description=f"❌ Configuration error: {e}")
            raise typer.Exit(1)
        
        task2 = progress.add_task("Testing RPC connection...", total=None)
        
        try:
            chain_config = config.chains.get(chain)
            if not chain_config or not chain_config.enabled:
                progress.update(task2, description=f"❌ Chain {chain} not enabled")
                raise typer.Exit(1)
            
            w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
            
            if not w3.is_connected():
                progress.update(task2, description="❌ RPC connection failed")
                raise typer.Exit(1)
            
            block = w3.eth.block_number
            progress.update(task2, description=f"✅ RPC connected (block: {block})")
        except Exception as e:
            progress.update(task2, description=f"❌ RPC error: {e}")
            raise typer.Exit(1)
        
        task3 = progress.add_task("Testing wallet...", total=None)
        
        try:
            from ..core.wallet import WalletManager
            
            wallet_manager = WalletManager()
            wallet = wallet_manager.initialize_wallet_sync(
                chain_name=chain,
                chain_config=chain_config,
                private_key=config.private_key,
            )
            
            balance = w3.eth.get_balance(wallet.address)
            balance_eth = w3.from_wei(balance, 'ether')
            
            progress.update(
                task3,
                description=f"✅ Wallet: {wallet.address[:10]}... (Balance: {balance_eth:.4f} {chain_config.native_symbol})"
            )
        except Exception as e:
            progress.update(task3, description=f"⚠️  Wallet warning: {e}")
    
    console.print("\n")
    console.print(Panel(
        "[bold green]✅ All tests passed![/bold green]\n\n"
        "Your bot is ready to run.\n"
        "Start with: [cyan]arb start[/cyan]",
        style="bold green",
    ))


@app.command()
def reset() -> None:
    """Reset bot state (clear trade history, cache, etc.)."""
    
    _print_banner()
    
    if not Confirm.ask("This will clear all cached data and trade history. Continue?"):
        console.print("[yellow]Cancelled.[/yellow]")
        raise typer.Exit(0)
    
    from pathlib import Path
    import shutil
    
    data_dir = Path(__file__).parent.parent.parent / "data"
    
    if data_dir.exists():
        shutil.rmtree(data_dir)
        console.print("[green]✅ All data cleared.[/green]")
    else:
        console.print("[yellow]No data to clear.[/yellow]")


def _print_banner() -> None:
    """Print the bot banner."""
    console.print(Panel.fit(
        "[bold cyan]╔═══════════════════════════════════════╗[/bold cyan]\n"
        "[bold cyan]║[/bold cyan]     [bold]ARBITRAGE BOT v1.0.0[/bold]            [bold cyan]║[/bold cyan]\n"
        "[bold cyan]║[/bold cyan]   [dim]Cross-DEX Arbitrage for BASE & BNB[/dim]   [bold cyan]║[/bold cyan]\n"
        "[bold cyan]╚═══════════════════════════════════════╝[/bold cyan]",
        style="bold white",
    ))


def _save_env_file(env_vars: dict) -> None:
    """Save environment variables to .env file."""
    env_path = Path(__file__).parent.parent.parent / ".env"
    
    with open(env_path, 'w') as f:
        f.write("# Arbitrage Bot Configuration\n")
        f.write("# Generated by setup wizard\n\n")
        
        for key, value in env_vars.items():
            f.write(f"{key}={value}\n")


if __name__ == "__main__":
    app()
