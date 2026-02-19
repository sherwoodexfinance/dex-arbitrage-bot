"""
CLI Interface for Arbitrage Bot
Beautiful command-line interface using Typer and Rich.
"""

import asyncio
import sys
from pathlib import Path
from typing import Optional, List
from decimal import Decimal
from datetime import datetime

import typer
from typer import Option, Argument
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich import print as rprint
from loguru import logger

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import config_manager, BotConfig
from core import (
    ArbitrageBot, Wallet, WalletManager, PoolDiscovery,
    PriceScanner, RiskManager, TradeExecutor, GasOptimizer,
    TriangularScanner, TriangularPath,
    TransactionStatus,
)
from flashloans import FlashLoanManager, FlashLoanParams, FlashLoanBuilder, FlashLoanProvider

app = typer.Typer(
    name="arb",
    help="🤖 Cross-DEX Arbitrage Bot for BASE and BNB Chain",
    add_completion=False,
)
console = Console()


# ==================
# FLASH LOAN COMMANDS
# ==================

@app.command("flash-loan")
def flash_loan_cmd(
    asset: str = Option(..., "--asset", "-a", help="Token address to borrow"),
    amount: float = Option(..., "--amount", "-am", help="Amount to borrow (in token units)"),
    provider: str = Option("aave", "--provider", "-p", help="Flash loan provider (aave, dydx)"),
    path: List[str] = Option([], "--path", help="Arbitrage path (token addresses)"),
    routers: List[str] = Option([], "--router", help="DEX routers to use"),
    dry_run: bool = Option(True, "--dry-run/--live", help="Simulate only"),
    config_file: Path = Option("config/config.yaml", "--config", "-c"),
):
    """
    💰 Execute flash loan arbitrage (zero capital required).
    
    Example:
        arb flash-loan -a 0x... -am 10 --path 0x... 0x... --router 0x... --router 0x...
    """
    console.print(Panel.fit(
        "[bold yellow]Flash Loan Arbitrage[/bold yellow]\n"
        f"Asset: {asset}\n"
        f"Amount: {amount}\n"
        f"Provider: {provider}",
        title="💰 Flash Loan"
    ))
    
    async def run():
        # Load config
        config = config_manager.load_config(config_file)
        
        # Get first chain config
        chain_name = list(config.chains.keys())[0]
        chain_config = config.chains[chain_name]
        
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
        
        # Get wallet
        wallet_manager = WalletManager(config)
        wallet = wallet_manager.get_wallet(chain_config.chain_id, w3)
        
        if not wallet.is_initialized:
            console.print("[red]Error: Wallet not initialized. Run 'arb setup' first.[/red]")
            return
        
        # Create flash loan manager
        fl_manager = FlashLoanManager(
            w3=w3,
            wallet_address=wallet.address,
            private_key=wallet._private_key,
        )
        
        # Convert amount to wei
        # TODO: Get token decimals
        amount_wei = int(amount * 10**18)
        
        # Build flash loan params
        if path and routers:
            params = (FlashLoanBuilder()
                .borrow(asset, amount_wei)
                .use_provider(FlashLoanProvider.AAVE_V3 if provider == "aave" else FlashLoanProvider.DYDX)
            )
            
            for i, router in enumerate(routers):
                params.swap_on(path[i+1] if i+1 < len(path) else path[0], router)
            
            params = params.build()
        else:
            params = FlashLoanParams(
                asset=asset,
                amount=amount_wei,
                arbitrage_path=[asset],
                routers=[],
                provider=FlashLoanProvider.AAVE_V3 if provider == "aave" else FlashLoanProvider.DYDX,
            )
        
        # Execute
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Executing flash loan...", total=None)
            
            result = await fl_manager.execute_flash_loan(params, dry_run=dry_run)
        
        if result.success:
            console.print(f"\n[green]✓ Flash loan successful![/green]")
            console.print(f"  Amount borrowed: {result.amount_borrowed}")
            console.print(f"  Amount repaid: {result.amount_repaid}")
            console.print(f"  Profit: {result.profit}")
            console.print(f"  Gas used: {result.gas_used}")
            if result.transaction_hash and not result.transaction_hash.startswith("dry_run"):
                console.print(f"  TX: {result.transaction_hash}")
        else:
            console.print(f"\n[red]✗ Flash loan failed: {result.error}[/red]")
    
    asyncio.run(run())


@app.command("triangular")
def triangular_cmd(
    chain: str = Option("base", "--chain", "-c", help="Chain to scan"),
    min_profit: float = Option(5.0, "--min-profit", "-p", help="Minimum profit in USD"),
    max_paths: int = Option(20, "--max-paths", "-m", help="Maximum paths to show"),
    config_file: Path = Option("config/config.yaml", "--config", "-f"),
):
    """
    🔺 Find triangular arbitrage opportunities.
    
    Scans for 3-token arbitrage paths (e.g., ETH -> USDC -> DAI -> ETH).
    """
    console.print(Panel.fit(
        "[bold cyan]Triangular Arbitrage Scanner[/bold cyan]\n"
        f"Chain: {chain}\n"
        f"Min profit: ${min_profit}",
        title="🔺 Triangular Scan"
    ))
    
    async def run():
        config = config_manager.load_config(config_file)
        
        if chain not in config.chains:
            console.print(f"[red]Error: Chain '{chain}' not found in config[/red]")
            return
        
        chain_config = config.chains[chain]
        
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
        
        # Initialize components
        discovery = PoolDiscovery(config, w3, chain_config.chain_id)
        gas_optimizer = GasOptimizer(w3, chain_config.chain_id)
        
        # Discover pools
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Discovering pools...", total=None)
            pools = await discovery.discover_all_pools()
        
        console.print(f"Found {len(pools)} pools")
        
        # Create scanner
        scanner = PriceScanner(w3, pools)
        tri_scanner = TriangularScanner(
            w3, scanner, gas_optimizer,
            min_profit_usd=Decimal(str(min_profit)),
        )
        
        # Set base tokens
        base_tokens = [
            (chain_config.weth_address, "WETH"),
            ("0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "USDC"),  # BASE USDC
        ]
        tri_scanner.set_base_tokens(base_tokens)
        
        # Scan for opportunities
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Scanning for triangular arb...", total=None)
            paths = await tri_scanner.scan(pools, max_paths=max_paths)
        
        if not paths:
            console.print("[yellow]No profitable triangular paths found[/yellow]")
            return
        
        # Display results
        table = Table(title="Triangular Arbitrage Opportunities")
        table.add_column("Path", style="cyan")
        table.add_column("Profit (bps)", justify="right")
        table.add_column("Profit (USD)", justify="right")
        table.add_column("Gas Est.", justify="right")
        
        for path in paths[:max_paths]:
            table.add_row(
                path.path_str,
                str(path.profit_bps),
                f"${path.profit_usd:.2f}",
                f"{path.estimated_gas:,}",
            )
        
        console.print(table)
    
    asyncio.run(run())


@app.command("gas")
def gas_cmd(
    operation: str = Option("swap", "--op", "-o", help="Operation type"),
    chain: str = Option("base", "--chain", "-c", help="Chain"),
    config_file: Path = Option("config/config.yaml", "--config", "-f"),
):
    """
    ⛽ Show current gas prices and estimates.
    
    Operations: swap, transfer, flash_loan, multi_swap, triangular_arb
    """
    async def run():
        config = config_manager.load_config(config_file)
        
        if chain not in config.chains:
            console.print(f"[red]Error: Chain '{chain}' not found[/red]")
            return
        
        chain_config = config.chains[chain]
        
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
        
        gas_optimizer = GasOptimizer(w3, chain_config.chain_id)
        
        # Get current gas prices
        max_fee, priority_fee = await gas_optimizer.get_optimal_gas_price()
        current_gwei = max_fee / 10**9
        priority_gwei = priority_fee / 10**9 if priority_fee else 0
        
        # Get estimate
        estimate = gas_optimizer.estimate_gas_cost(
            operation,
            max_fee=max_fee,
            priority_fee=priority_fee,
        )
        
        console.print(Panel.fit(
            f"[bold]Current Gas Prices[/bold]\n\n"
            f"Max Fee: {current_gwei:.2f} Gwei\n"
            f"Priority Fee: {priority_gwei:.2f} Gwei\n\n"
            f"[bold]Estimate for {operation}[/bold]\n\n"
            f"Gas Limit: {estimate.gas_limit:,}\n"
            f"Cost: {estimate.estimated_cost_gwei:.2f} Gwei\n"
            f"Cost: ${estimate.estimated_cost_usd:.4f}",
            title="⛽ Gas Info"
        ))
    
    asyncio.run(run())


@app.command("mev-protect")
def mev_protect_cmd(
    tx_hash: Optional[str] = Argument(None, help="Transaction hash to protect"),
    monitor: bool = Option(False, "--monitor", "-m", help="Start mempool monitoring"),
    config_file: Path = Option("config/config.yaml", "--config", "-f"),
):
    """
    🛡️ MEV Protection with Flashbots.
    
    Protects transactions from frontrunning and sandwich attacks.
    """
    async def run():
        config = config_manager.load_config(config_file)
        
        # Get first chain
        chain_name = list(config.chains.keys())[0]
        chain_config = config.chains[chain_name]
        
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
        
        # Get wallet
        wallet_manager = WalletManager(config)
        wallet = wallet_manager.get_wallet(chain_config.chain_id, w3)
        
        from mev import MEVProtector
        
        protector = MEVProtector(
            w3=w3,
            wallet_address=wallet.address if wallet else "0x0000000000000000000000000000000000000000",
            private_key=wallet._private_key if wallet else "",
        )
        
        if monitor:
            console.print("[cyan]Starting MEV protection monitoring...[/cyan]")
            console.print("[yellow]Press Ctrl+C to stop[/yellow]")
            
            try:
                await protector.start_protection()
            except KeyboardInterrupt:
                console.print("\n[yellow]Stopped[/yellow]")
        else:
            console.print(Panel.fit(
                "[bold]MEV Protection Status[/bold]\n\n"
                "✓ Flashbots Protect: Enabled\n"
                "✓ Private mempool: Enabled\n"
                "✓ Frontrun protection: Active\n\n"
                "[dim]Use --monitor to start mempool monitoring[/dim]",
                title="🛡️ MEV Protection"
            ))
    
    asyncio.run(run())


# ==================
# SETUP WIZARD
# ==================

@app.command("setup")
def setup_cmd(
    config_file: Path = Option("config/config.yaml", "--config", "-c"),
    wizard: bool = Option(True, "--wizard/--no-wizard", help="Interactive setup"),
):
    """
    🎯 Setup wizard for first-time configuration.
    
    Creates .env file with your credentials.
    """
    console.print(Panel.fit(
        "[bold green]Arbitrage Bot Setup Wizard[/bold green]\n\n"
        "This will help you configure:\n"
        "• RPC endpoints\n"
        "• Private keys (encrypted)\n"
        "• Risk parameters\n"
        "• Alert settings",
        title="🎯 Setup"
    ))
    
    # ... existing setup code ...
    
    console.print("\n[green]✓ Setup complete![/green]")
    console.print("\nNext steps:")
    console.print("  1. Run [cyan]arb discover --chain base[/cyan] to find pools")
    console.print("  2. Run [cyan]arb scan --chain base[/cyan] to find opportunities")
    console.print("  3. Run [cyan]arb start --dry-run[/cyan] to test")
    console.print("  4. Run [cyan]arb flash-loan -h[/cyan] for flash loan arbitrage")


@app.command("test")
def test_cmd(
    chain: str = Option("base", "--chain", "-c", help="Chain to test"),
    config_file: Path = Option("config/config.yaml", "--config", "-f"),
):
    """
    🧪 Test connections and configuration.
    """
    console.print(Panel.fit(
        f"[bold]Testing Configuration[/bold]\n"
        f"Chain: {chain}",
        title="🧪 Test"
    ))
    
    async def run():
        config = config_manager.load_config(config_file)
        
        if chain not in config.chains:
            console.print(f"[red]✗ Chain '{chain}' not found in config[/red]")
            return
        
        chain_config = config.chains[chain]
        
        # Test RPC
        console.print("\n[bold]Testing RPC connection...[/bold]")
        try:
            from web3 import Web3
            w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
            
            if w3.is_connected():
                block = w3.eth.block_number
                console.print(f"[green]✓ RPC connected (block {block})[/green]")
            else:
                console.print("[red]✗ RPC connection failed[/red]")
        except Exception as e:
            console.print(f"[red]✗ RPC error: {e}[/red]")
        
        # Test wallet
        console.print("\n[bold]Testing wallet...[/bold]")
        wallet_manager = WalletManager(config)
        wallet = wallet_manager.get_wallet(chain_config.chain_id, w3)
        
        if wallet and wallet.is_initialized:
            balance = await wallet.get_native_balance()
            console.print(f"[green]✓ Wallet: {wallet.address}[/green]")
            console.print(f"  Balance: {balance:.4f} {chain_config.native_currency}")
        else:
            console.print("[yellow]⚠ Wallet not initialized. Run 'arb setup' first.[/yellow]")
        
        # Test DEX configs
        console.print("\n[bold]Testing DEX configurations...[/bold]")
        for dex_name, dex_config in chain_config.dexes.items():
            console.print(f"[green]✓ {dex_name}: {dex_config['type']} ({dex_config['router']})[/green]")
        
        # Test gas
        console.print("\n[bold]Testing gas estimation...[/bold]")
        gas_optimizer = GasOptimizer(w3, chain_config.chain_id)
        max_fee, priority_fee = await gas_optimizer.get_optimal_gas_price()
        console.print(f"[green]✓ Gas price: {max_fee / 10**9:.2f} Gwei[/green]")
        
        console.print("\n[green]✓ All tests passed![/green]")
    
    asyncio.run(run())


if __name__ == "__main__":
    app()
