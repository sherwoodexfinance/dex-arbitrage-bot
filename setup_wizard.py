#!/usr/bin/env python3
"""
Mainnet Setup Wizard
Guides you through mainnet deployment step-by-step.
"""

import os
import sys
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.table import Table
from rich import print as rprint

console = Console()

def print_header():
    console.clear()
    console.print(Panel.fit(
        "[bold cyan]🚀 MAINNET SETUP WIZARD[/bold cyan]\n\n"
        "[yellow]This wizard will guide you through:[/yellow]\n"
        "1. Configuration setup\n"
        "2. Wallet connection\n"
        "3. Network testing\n"
        "4. First flash loan\n\n"
        "[red]⚠️ MAINNET = Real Money ⚠️[/red]",
        title="Arbitrage Bot"
    ))

def check_env_file():
    """Check if .env exists and has required values."""
    env_path = Path(".env")
    
    if not env_path.exists():
        console.print("[red]❌ .env file not found![/red]")
        return False
    
    # Check for placeholder values
    with open(env_path) as f:
        content = f.read()
        
    if "your_private_key_here" in content:
        console.print("[yellow]⚠️ .env file exists but needs configuration[/yellow]")
        return False
    
    return True

def get_wallet_info():
    """Get wallet address and balance info."""
    try:
        from web3 import Web3
        from eth_account import Account
        from dotenv import load_dotenv
        
        load_dotenv()
        
        # Check BASE
        base_key = os.getenv("BASE_PRIVATE_KEY", "")
        if base_key and base_key != "your_private_key_here_without_0x_prefix":
            account = Account.from_key(base_key if base_key.startswith("0x") else f"0x{base_key}")
            
            # Connect to BASE
            rpc = os.getenv("BASE_RPC_URL", "https://mainnet.base.org")
            w3 = Web3(Web3.HTTPProvider(rpc))
            
            if w3.is_connected():
                balance = w3.eth.get_balance(account.address)
                balance_eth = w3.from_wei(balance, 'ether')
                
                table = Table(title="Wallet Status")
                table.add_column("Chain", style="cyan")
                table.add_column("Address", style="green")
                table.add_column("Balance", style="yellow")
                
                table.add_row(
                    "BASE",
                    account.address,
                    f"{balance_eth:.4f} ETH"
                )
                
                console.print(table)
                
                if balance_eth < 0.01:
                    console.print("[red]⚠️ Low balance! Need at least 0.01 ETH for gas[/red]")
                    return False
                else:
                    console.print(f"[green]✓ Sufficient balance: {balance_eth:.4f} ETH[/green]")
                    return True
            else:
                console.print("[red]❌ Cannot connect to BASE network[/red]")
                return False
    except Exception as e:
        console.print(f"[red]Error checking wallet: {e}[/red]")
        return False
    
    return False

def test_network_connection():
    """Test connection to networks."""
    console.print("\n[cyan]Testing network connections...[/cyan]")
    
    results = {}
    
    # Test BASE
    try:
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider("https://mainnet.base.org"))
        if w3.is_connected():
            block = w3.eth.block_number
            results['BASE'] = True
            console.print(f"[green]✓ BASE connected - Block {block}[/green]")
        else:
            results['BASE'] = False
            console.print("[red]✗ BASE connection failed[/red]")
    except Exception as e:
        results['BASE'] = False
        console.print(f"[red]✗ BASE error: {e}[/red]")
    
    # Test BNB
    try:
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider("https://bsc-dataseed.binance.org"))
        if w3.is_connected():
            block = w3.eth.block_number
            results['BNB'] = True
            console.print(f"[green]✓ BNB Chain connected - Block {block}[/green]")
        else:
            results['BNB'] = False
            console.print("[red]✗ BNB connection failed[/red]")
    except Exception as e:
        results['BNB'] = False
        console.print(f"[red]✗ BNB error: {e}[/red]")
    
    return all(results.values())

def main():
    print_header()
    
    # Step 1: Check .env
    console.print("\n[bold]Step 1: Configuration File[/bold]")
    
    if check_env_file():
        console.print("[green]✓ .env file configured[/green]")
    else:
        console.print("\n[yellow]Please edit .env file with your settings:[/yellow]")
        console.print("[cyan]nano .env[/cyan]")
        console.print("\n[yellow]Required fields:[/yellow]")
        console.print("  • BASE_PRIVATE_KEY or BNB_PRIVATE_KEY")
        console.print("  • Optional: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID")
        
        if not Confirm.ask("\nHave you configured .env file?"):
            console.print("\n[red]Please configure .env first, then run again.[/red]")
            return
    
    # Step 2: Network test
    console.print("\n[bold]Step 2: Network Connection[/bold]")
    
    if not test_network_connection():
        console.print("\n[red]❌ Network connection failed[/red]")
        console.print("[yellow]Check your internet connection and RPC URLs[/yellow]")
        return
    
    # Step 3: Wallet check
    console.print("\n[bold]Step 3: Wallet Setup[/bold]")
    
    if not get_wallet_info():
        console.print("\n[yellow]Please ensure:[/yellow]")
        console.print("  • Private key is correct in .env")
        console.print("  • Wallet has at least 0.01 ETH for gas")
        console.print("  • RPC URL is accessible")
        return
    
    # Step 4: Ready for first trade
    console.print("\n" + "="*60)
    console.print(Panel.fit(
        "[bold green]🎉 SETUP COMPLETE![/bold green]\n\n"
        "[cyan]You're ready to execute your first flash loan![/cyan]\n\n"
        "[yellow]Next command:[/yellow]\n"
        "[bold]arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1 --provider aave --dry-run[/bold]\n\n"
        "[dim]This will simulate a 1 WETH flash loan (no real money)[/dim]",
        title="✅ Ready for Trading"
    ))
    
    # Ask if they want to proceed
    if Confirm.ask("\nExecute dry-run flash loan now?"):
        console.print("\n[cyan]Running dry-run flash loan...[/cyan]")
        os.system("arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1 --provider aave --dry-run")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]Setup cancelled[/yellow]")
    except Exception as e:
        console.print(f"\n[red]Error: {e}[/red]")
        import traceback
        traceback.print_exc()
