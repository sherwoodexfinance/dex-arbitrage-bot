"""
Flash Loan Module
Aave V3 and DyDx flash loan integration for zero-capital arbitrage.
"""

import asyncio
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from web3 import Web3
from eth_account.account import Account
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import load_abi, ERC20_ABI


class FlashLoanProvider(Enum):
    AAVE_V3 = "aave_v3"
    DYDX = "dydx"
    BALANCER = "balancer"


@dataclass
class FlashLoanParams:
    """Parameters for flash loan execution."""
    asset: str
    amount: int
    arbitrage_path: List[str]
    routers: List[str]
    fees: List[int] = field(default_factory=list)
    provider: FlashLoanProvider = FlashLoanProvider.AAVE_V3


@dataclass
class FlashLoanResult:
    """Result of flash loan execution."""
    success: bool
    amount_borrowed: int
    amount_repaid: int
    profit: int
    gas_used: int
    transaction_hash: Optional[str] = None
    error: Optional[str] = None


class FlashLoanManager:
    """
    Manages flash loans for arbitrage operations.
    
    Supported providers:
    - Aave V3: 0.09% fee
    - DyDx: 0% fee (requires Dai)
    - Balancer: 0% fee
    
    Features:
    - Zero capital required
    - Automatic contract deployment
    - Profit validation before execution
    """
    
    # Aave V3 Pool addresses by chain
    AAVE_POOLS = {
        8453: "0x3686e0F0a7293ADd729f74A3b2Bf5FdD8a7F5F4E",  # BASE
        56: "0x4F01AeD16D97E3aB5ab2B501154DC9bb0F1A5A2C",   # BNB Chain
        1: "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2",    # Ethereum
    }
    
    # Aave V3 fee (0.09%)
    AAVE_FEE_BPS = 9  # basis points
    
    # DyDx Solo Margin addresses
    DYDX_SOLO = {
        1: "0x1E0447b19BB6EcFdAe1e4AE1694b0C3659614e4e",  # Ethereum
    }
    
    def __init__(
        self,
        w3: Web3,
        wallet_address: str,
        private_key: str,
        flash_loan_contract_address: Optional[str] = None,
    ):
        self.w3 = w3
        self.wallet_address = Web3.to_checksum_address(wallet_address)
        self._private_key = private_key
        self.contract_address = flash_loan_contract_address
        
        self.chain_id = w3.eth.chain_id
        self._aave_pool_abi = None
        self._flash_loan_contract = None
        
    @property
    def aave_pool_address(self) -> Optional[str]:
        """Get Aave pool address for current chain."""
        return self.AAVE_POOLS.get(self.chain_id)
    
    def get_flash_loan_fee(self, provider: FlashLoanProvider) -> Decimal:
        """Get flash loan fee percentage."""
        fees = {
            FlashLoanProvider.AAVE_V3: Decimal("0.09"),
            FlashLoanProvider.DYDX: Decimal("0.0"),
            FlashLoanProvider.BALANCER: Decimal("0.0"),
        }
        return fees.get(provider, Decimal("0.09"))
    
    def calculate_required_profit(
        self,
        amount: int,
        provider: FlashLoanProvider = FlashLoanProvider.AAVE_V3,
    ) -> int:
        """
        Calculate minimum profit needed to cover flash loan fee.
        
        Includes:
        - Flash loan fee
        - Gas costs (estimated)
        - Safety margin (5%)
        """
        fee_pct = self.get_flash_loan_fee(provider)
        flash_loan_fee = int(amount * fee_pct / 100)
        
        # Estimate gas cost (varies by chain)
        gas_price = self.w3.eth.gas_price
        estimated_gas = 500_000  # Conservative estimate for flash loan + arbitrage
        gas_cost = gas_price * estimated_gas
        
        # Get native token price in borrowed asset (simplified)
        # In production, would need oracle or DEX price
        native_token_cost = gas_cost
        
        # Total required
        min_profit = flash_loan_fee + native_token_cost
        safety_margin = int(min_profit * 0.05)
        
        return min_profit + safety_margin
    
    async def execute_flash_loan(
        self,
        params: FlashLoanParams,
        dry_run: bool = True,
    ) -> FlashLoanResult:
        """
        Execute flash loan arbitrage.
        
        Args:
            params: Flash loan parameters
            dry_run: If True, simulate without executing
            
        Returns:
            FlashLoanResult with execution details
        """
        logger.info(
            f"Flash loan request: {params.amount} of {params.asset} "
            f"via {params.provider.value}"
        )
        
        # Validate profit potential
        min_profit = self.calculate_required_profit(
            params.amount,
            params.provider
        )
        
        # Estimate profit from arbitrage path
        estimated_profit = await self._estimate_arbitrage_profit(params)
        
        if estimated_profit < min_profit:
            return FlashLoanResult(
                success=False,
                amount_borrowed=params.amount,
                amount_repaid=0,
                profit=0,
                gas_used=0,
                error=f"Insufficient profit: estimated {estimated_profit}, "
                      f"required {min_profit}",
            )
        
        if dry_run:
            logger.info(f"[DRY RUN] Would execute flash loan for {params.amount}")
            return FlashLoanResult(
                success=True,
                amount_borrowed=params.amount,
                amount_repaid=params.amount + int(params.amount * 0.0009),
                profit=estimated_profit,
                gas_used=500_000,
                transaction_hash="dry_run_" + "0" * 64,
            )
        
        # Execute actual flash loan
        return await self._execute_flash_loan_transaction(params)
    
    async def _estimate_arbitrage_profit(self, params: FlashLoanParams) -> int:
        """Estimate profit from arbitrage path."""
        try:
            current_amount = params.amount
            
            for i, router in enumerate(params.routers):
                # Get quote from router
                router_contract = self.w3.eth.contract(
                    address=Web3.to_checksum_address(router),
                    abi=load_abi("uniswap_v2_router")
                )
                
                path = [params.arbitrage_path[i], params.arbitrage_path[i + 1]]
                amounts = await asyncio.to_thread(
                    router_contract.functions.getAmountsOut.call,
                    current_amount,
                    path
                )
                
                current_amount = amounts[-1]
            
            profit = current_amount - params.amount
            return max(0, profit)
            
        except Exception as e:
            logger.error(f"Failed to estimate arbitrage profit: {e}")
            return 0
    
    async def _execute_flash_loan_transaction(
        self,
        params: FlashLoanParams,
    ) -> FlashLoanResult:
        """Execute the actual flash loan transaction."""
        try:
            if not self.contract_address:
                return FlashLoanResult(
                    success=False,
                    amount_borrowed=0,
                    amount_repaid=0,
                    profit=0,
                    gas_used=0,
                    error="Flash loan contract not deployed",
                )
            
            contract = self.w3.eth.contract(
                address=Web3.to_checksum_address(self.contract_address),
                abi=load_abi("flash_loan_arbitrage")  # Contract ABI
            )
            
            # Encode params
            encoded_params = self._encode_arbitrage_params(params)
            
            # Build transaction
            tx = await asyncio.to_thread(
                contract.functions.executeFlashLoan(
                    Web3.to_checksum_address(params.asset),
                    params.amount,
                    encoded_params,
                ).build_transaction,
                {
                    'from': self.wallet_address,
                    'gas': 2_000_000,
                    'gasPrice': self.w3.eth.gas_price,
                    'nonce': self.w3.eth.get_transaction_count(self.wallet_address),
                }
            )
            
            # Sign and send
            signed = Account.sign_transaction(tx, self._private_key)
            tx_hash = await asyncio.to_thread(
                self.w3.eth.send_raw_transaction,
                signed.raw_transaction
            )
            
            # Wait for receipt
            receipt = await asyncio.to_thread(
                self.w3.eth.wait_for_transaction_receipt,
                tx_hash,
                timeout=300
            )
            
            if receipt['status'] == 1:
                # Decode events to get profit
                profit = self._decode_profit_from_receipt(receipt)
                
                return FlashLoanResult(
                    success=True,
                    amount_borrowed=params.amount,
                    amount_repaid=params.amount + int(params.amount * 0.0009),
                    profit=profit,
                    gas_used=receipt['gasUsed'],
                    transaction_hash=tx_hash.hex(),
                )
            else:
                return FlashLoanResult(
                    success=False,
                    amount_borrowed=params.amount,
                    amount_repaid=0,
                    profit=0,
                    gas_used=receipt['gasUsed'],
                    error="Transaction reverted",
                )
                
        except Exception as e:
            logger.error(f"Flash loan execution failed: {e}")
            return FlashLoanResult(
                success=False,
                amount_borrowed=0,
                amount_repaid=0,
                profit=0,
                gas_used=0,
                error=str(e),
            )
    
    def _encode_arbitrage_params(self, params: FlashLoanParams) -> bytes:
        """Encode arbitrage parameters for the contract."""
        return self.w3.codec.encode_abi(
            ['address[]', 'address[]', 'uint24[]'],
            [
                [Web3.to_checksum_address(p) for p in params.arbitrage_path],
                [Web3.to_checksum_address(r) for r in params.routers],
                params.fees or [3000] * len(params.routers),
            ]
        )
    
    def _decode_profit_from_receipt(self, receipt: Dict) -> int:
        """Decode profit from transaction receipt."""
        # Parse ArbitrageExecuted event
        # This is simplified - in production would parse actual event
        return 0
    
    async def deploy_flash_loan_contract(
        self,
        bytecode: str,
        approved_routers: List[str],
    ) -> str:
        """Deploy flash loan arbitrage contract."""
        logger.info("Deploying flash loan arbitrage contract...")
        
        # Build deployment transaction
        contract = self.w3.eth.contract(abi=[], bytecode=bytecode)
        
        tx = await asyncio.to_thread(
            contract.constructor().build_transaction,
            {
                'from': self.wallet_address,
                'gas': 5_000_000,
                'gasPrice': self.w3.eth.gas_price,
                'nonce': self.w3.eth.get_transaction_count(self.wallet_address),
            }
        )
        
        signed = Account.sign_transaction(tx, self._private_key)
        tx_hash = await asyncio.to_thread(
            self.w3.eth.send_raw_transaction,
            signed.raw_transaction
        )
        
        receipt = await asyncio.to_thread(
            self.w3.eth.wait_for_transaction_receipt,
            tx_hash,
            timeout=300
        )
        
        contract_address = receipt['contractAddress']
        self.contract_address = contract_address
        
        # Approve routers
        contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=load_abi("flash_loan_arbitrage")
        )
        
        for router in approved_routers:
            tx = await asyncio.to_thread(
                contract.functions.approveRouter(
                    Web3.to_checksum_address(router)
                ).build_transaction,
                {
                    'from': self.wallet_address,
                    'gas': 100_000,
                    'gasPrice': self.w3.eth.gas_price,
                    'nonce': self.w3.eth.get_transaction_count(self.wallet_address),
                }
            )
            
            signed = Account.sign_transaction(tx, self._private_key)
            await asyncio.to_thread(
                self.w3.eth.send_raw_transaction,
                signed.raw_transaction
            )
        
        logger.info(f"Flash loan contract deployed at {contract_address}")
        return contract_address


class FlashLoanBuilder:
    """
    Builder pattern for creating flash loan arbitrage opportunities.
    
    Usage:
        flash_loan = (FlashLoanBuilder()
            .borrow(WETH, 10 * 10**18)
            .swap_on(WETH_USDC, UniswapV3Router)
            .swap_on(USDC_DAI, SushiSwapRouter)
            .swap_on(DAI_WETH, PancakeRouter)
            .build())
    """
    
    def __init__(self):
        self._asset: Optional[str] = None
        self._amount: int = 0
        self._path: List[str] = []
        self._routers: List[str] = []
        self._fees: List[int] = []
        self._provider: FlashLoanProvider = FlashLoanProvider.AAVE_V3
    
    def borrow(self, asset: str, amount: int) -> 'FlashLoanBuilder':
        """Set asset and amount to borrow."""
        self._asset = asset
        self._amount = amount
        if not self._path:
            self._path.append(asset)
        return self
    
    def swap_on(
        self,
        token_out: str,
        router: str,
        fee: int = 3000,
    ) -> 'FlashLoanBuilder':
        """Add a swap step."""
        self._path.append(token_out)
        self._routers.append(router)
        self._fees.append(fee)
        return self
    
    def use_provider(self, provider: FlashLoanProvider) -> 'FlashLoanBuilder':
        """Set flash loan provider."""
        self._provider = provider
        return self
    
    def build(self) -> FlashLoanParams:
        """Build flash loan parameters."""
        if not self._asset or self._amount == 0:
            raise ValueError("Must call borrow() first")
        
        if len(self._routers) == 0:
            raise ValueError("Must have at least one swap")
        
        if len(self._path) != len(self._routers) + 1:
            raise ValueError("Path length must be routers + 1")
        
        return FlashLoanParams(
            asset=self._asset,
            amount=self._amount,
            arbitrage_path=self._path,
            routers=self._routers,
            fees=self._fees,
            provider=self._provider,
        )
    
    def validate_circular(self) -> bool:
        """Validate that path returns to start asset."""
        return len(self._path) >= 2 and self._path[0] == self._path[-1]
