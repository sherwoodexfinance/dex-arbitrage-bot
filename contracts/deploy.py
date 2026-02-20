"""
Flash Loan Contract Deployment Script
Deploys FlashLoanArbitrage.sol to testnet/mainnet.
"""

import asyncio
import sys
from decimal import Decimal
from pathlib import Path
from typing import Optional

from eth_account import Account
from rich.console import Console
from rich.prompt import Prompt, Confirm
from web3 import Web3

console = Console()


class ContractDeployer:
    """Deploy FlashLoanArbitrage contracts."""
    
    AAVE_PROVIDERS = {
        8453: "0x3686e0F0a7293ADd729f74A3b2Bf5FdD8a7F5F4E",  # BASE
        56: "0x4F01AeD16D97E3aB5ab2B501154DC9bb0F1A5A2C",   # BNB Chain
        1: "0x2f39d218133EFaB8F2B819B1066c7E434Ad62E85",    # Ethereum
    }
    
    def __init__(self, w3: Web3, private_key: str, chain_id: int):
        self.w3 = w3
        self.chain_id = chain_id
        self.account = Account.from_key(private_key)
    
    async def deploy_flash_loan_contract(
        self,
        profit_recipient: Optional[str] = None,
        confirm_deployment: bool = True,
    ) -> str:
        """Deploy FlashLoanArbitrage contract."""
        if self.chain_id not in self.AAVE_PROVIDERS:
            raise ValueError(f"Aave not deployed on chain {self.chain_id}")
        
        aave_provider = self.AAVE_PROVIDERS[self.chain_id]
        profit_recipient = profit_recipient or self.account.address
        
        console.print(f"\n[bold]Deploying FlashLoanArbitrage Contract[/bold]")
        console.print(f"  Chain ID: {self.chain_id}")
        console.print(f"  Deployer: {self.account.address}")
        console.print(f"  Aave Provider: {aave_provider}")
        console.print(f"  Profit Recipient: {profit_recipient}")
        
        gas_price = self.w3.eth.gas_price
        estimated_gas = 3_000_000
        deployment_cost = Web3.from_wei(gas_price * estimated_gas, 'ether')
        
        console.print(f"\n[yellow]Estimated deployment cost: {deployment_cost:.4f} ETH[/yellow]")
        
        if confirm_deployment:
            if not Confirm.ask("Proceed with deployment?"):
                console.print("[red]Deployment cancelled[/red]")
                return ""
        
        console.print("\n[cyan]Deployment steps:[/cyan]")
        console.print("1. Compile FlashLoanArbitrage.sol with Hardhat or Foundry")
        console.print("2. Deploy bytecode to chain")
        console.print("3. Verify contract on explorer")
        console.print("4. Save contract address to config")
        
        console.print("\n[yellow]Note: For actual deployment, use Hardhat or Foundry[/yellow]")
        console.print("[dim]Run: cd contracts && npx hardhat run scripts/deploy.js --network base[/dim]")
        
        return "0x0000000000000000000000000000000000000000"
    
    async def estimate_deployment_cost(self) -> Decimal:
        """Estimate deployment cost in ETH."""
        gas_price = self.w3.eth.gas_price
        estimated_gas = 3_000_000
        return Decimal(str(Web3.from_wei(gas_price * estimated_gas, 'ether')))


async def main():
    console.print("[bold]Flash Loan Contract Deployment[/bold]\n")
    
    chain = Prompt.ask(
        "Select chain",
        choices=["base_sepolia", "base", "bnb_testnet", "bnb"],
        default="base_sepolia"
    )
    
    console.print(f"\n[bold green]Selected: {chain}[/bold green]")
    console.print("\n[bold]Instructions:[/bold]")
    console.print("1. Ensure you have testnet ETH for deployment")
    console.print("2. Use Hardhat or Foundry for actual deployment")
    console.print("3. Save the deployed contract address")
    
    console.print("\n[bold]Testnet Faucets:[/bold]")
    if chain == "base_sepolia":
        console.print("  https://faucet.quicknode.com/ethereum/base-sepolia")
    elif chain == "bnb_testnet":
        console.print("  https://testnet.bnbchain.org/faucet-smart")
    
    console.print("\n[bold]Deployment Command:[/bold]")
    console.print(f"  [cyan]npx hardhat run scripts/deploy.js --network {chain}[/cyan]")


if __name__ == "__main__":
    asyncio.run(main())
