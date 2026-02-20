"""
Trade Executor Module
Builds and executes arbitrage transactions across DEXes.
"""

import asyncio
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional
from enum import Enum
from pathlib import Path

from eth_account.datastructures import SignedTransaction
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from web3 import Web3
from web3.exceptions import ContractLogicError, TransactionNotFound
from loguru import logger

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import UNISWAP_V2_ROUTER_ABI, UNISWAP_V3_QUOTER_ABI, ERC20_ABI

from .wallet import Wallet
from .pool_discovery import LiquidityPool as PoolInfo, DEXType
from .scanner import ArbitrageOpportunity
from .risk import TradeRecord


class TransactionStatus(Enum):
    """Transaction status."""
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass
class TransactionResult:
    """Result of a transaction execution."""
    status: TransactionStatus
    tx_hash: Optional[str] = None
    gas_used: Optional[int] = None
    gas_price: Optional[int] = None
    actual_profit: Optional[Decimal] = None
    error: Optional[str] = None
    receipt: Optional[dict] = None


class TradeExecutor:
    """Executes arbitrage trades across DEXes."""
    
    MAX_GAS_V2 = 500000
    MAX_GAS_V3 = 600000
    APPROVAL_GAS = 100000
    DEFAULT_DEADLINE_MINUTES = 20
    
    def __init__(
        self,
        w3: Web3,
        wallet: Wallet,
        chain_id: int,
        chain_name: str,
        gas_multiplier: float = 1.1,
        max_gas_price_gwei: int = 50,
        slippage_tolerance: float = 0.005,
        dry_run: bool = True,
    ):
        self.w3 = w3
        self.wallet = wallet
        self.chain_id = chain_id
        self.chain_name = chain_name
        self.gas_multiplier = gas_multiplier
        self.max_gas_price_gwei = max_gas_price_gwei
        self.slippage_tolerance = slippage_tolerance
        self.dry_run = dry_run
        
        self._router_contracts: dict[str, any] = {}
    
    async def execute_arbitrage(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> TransactionResult:
        """Execute an arbitrage trade."""
        logger.info(
            f"Executing arbitrage: {opportunity.pair_symbol} | "
            f"Buy: {opportunity.buy_dex} Sell: {opportunity.sell_dex} | "
            f"Expected profit: ${opportunity.net_profit_usd:.2f}"
        )
        
        if self.dry_run:
            return await self._simulate_arbitrage(opportunity)
        
        try:
            gas_price = await self._get_gas_price()
            
            if gas_price > self.max_gas_price_gwei * 1e9:
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    error=f"Gas price too high: {gas_price / 1e9:.1f} gwei"
                )
            
            buy_approved = await self._ensure_approval(
                opportunity.token_in,
                opportunity.buy_pool,
                opportunity.amount_in,
                gas_price,
            )
            
            if not buy_approved:
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    error="Failed to approve token for buy"
                )
            
            tx_result = await self._execute_swap_sequence(
                opportunity=opportunity,
                gas_price=gas_price,
            )
            
            return tx_result
            
        except Exception as e:
            logger.exception(f"Arbitrage execution failed: {e}")
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=str(e)
            )
    
    async def _simulate_arbitrage(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> TransactionResult:
        """Simulate arbitrage without executing."""
        logger.info(
            f"[DRY-RUN] Simulating: {opportunity.pair_symbol} | "
            f"Buy {opportunity.amount_in} on {opportunity.buy_dex} -> "
            f"Sell on {opportunity.sell_dex} | "
            f"Expected profit: ${opportunity.net_profit_usd:.2f}"
        )
        
        await asyncio.sleep(0.5)
        
        return TransactionResult(
            status=TransactionStatus.SUCCESS,
            tx_hash="0x" + "0" * 64,
            gas_used=350000,
            gas_price=2_000_000_000,
            actual_profit=opportunity.net_profit_usd,
        )
    
    async def _execute_swap_sequence(
        self,
        opportunity: ArbitrageOpportunity,
        gas_price: int,
    ) -> TransactionResult:
        """Execute buy and sell swaps in sequence."""
        buy_result = await self._execute_buy_swap(
            opportunity=opportunity,
            gas_price=gas_price,
        )
        
        if buy_result.status != TransactionStatus.SUCCESS:
            return buy_result
        
        intermediate_amount = buy_result.actual_profit
        
        sell_result = await self._execute_sell_swap(
            opportunity=opportunity,
            intermediate_amount=intermediate_amount,
            gas_price=gas_price,
        )
        
        return sell_result
    
    async def _execute_buy_swap(
        self,
        opportunity: ArbitrageOpportunity,
        gas_price: int,
    ) -> TransactionResult:
        """Execute the buy swap."""
        pool = opportunity.buy_pool
        amount_in = opportunity.amount_in
        min_amount_out = int(opportunity.expected_amount_out_buy * (1 - self.slippage_tolerance))
        
        if pool.dex_type == DEXType.UNISWAP_V2:
            return await self._execute_v2_swap(
                router_address=self._get_router_address(pool),
                token_in=opportunity.token_in,
                token_out=opportunity.token_out,
                amount_in=amount_in,
                min_amount_out=min_amount_out,
                gas_price=gas_price,
            )
        else:
            return await self._execute_v3_swap(
                pool=pool,
                token_in=opportunity.token_in,
                token_out=opportunity.token_out,
                amount_in=amount_in,
                min_amount_out=min_amount_out,
                gas_price=gas_price,
            )
    
    async def _execute_sell_swap(
        self,
        opportunity: ArbitrageOpportunity,
        intermediate_amount: int,
        gas_price: int,
    ) -> TransactionResult:
        """Execute the sell swap."""
        pool = opportunity.sell_pool
        amount_in = intermediate_amount
        min_amount_out = int(opportunity.amount_in * (1 + opportunity.net_profit_usd / 100))
        
        if pool.dex_type == DEXType.UNISWAP_V2:
            return await self._execute_v2_swap(
                router_address=self._get_router_address(pool),
                token_in=opportunity.token_out,
                token_out=opportunity.token_in,
                amount_in=amount_in,
                min_amount_out=min_amount_out,
                gas_price=gas_price,
            )
        else:
            return await self._execute_v3_swap(
                pool=pool,
                token_in=opportunity.token_out,
                token_out=opportunity.token_in,
                amount_in=amount_in,
                min_amount_out=min_amount_out,
                gas_price=gas_price,
            )
    
    async def _execute_v2_swap(
        self,
        router_address: str,
        token_in: str,
        token_out: str,
        amount_in: int,
        min_amount_out: int,
        gas_price: int,
    ) -> TransactionResult:
        """Execute a V2 swap."""
        router = self._get_router_contract(router_address)
        
        path = [
            Web3.to_checksum_address(token_in),
            Web3.to_checksum_address(token_out)
        ]
        
        deadline = int(time.time()) + self.DEFAULT_DEADLINE_MINUTES * 60
        
        nonce = self.wallet.get_next_nonce()
        
        try:
            tx = router.functions.swapExactTokensForTokens(
                amount_in,
                min_amount_out,
                path,
                self.wallet.address,
                deadline
            ).build_transaction({
                'from': self.wallet.address,
                'nonce': nonce,
                'gas': self.MAX_GAS_V2,
                'gasPrice': int(gas_price * self.gas_multiplier),
                'chainId': self.chain_id,
            })
            
            gas_estimate = await self._estimate_gas(tx)
            tx['gas'] = int(gas_estimate * self.gas_multiplier)
            
            signed_tx = self.wallet.sign_transaction(tx)
            
            tx_hash = await self.wallet.send_transaction(signed_tx)
            logger.info(f"V2 swap sent: {tx_hash}")
            
            receipt = await self.wallet.wait_for_transaction(tx_hash)
            
            if receipt['status'] == 1:
                return TransactionResult(
                    status=TransactionStatus.SUCCESS,
                    tx_hash=tx_hash,
                    gas_used=receipt['gasUsed'],
                    gas_price=receipt.get('effectiveGasPrice', gas_price),
                    receipt=receipt,
                )
            else:
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    tx_hash=tx_hash,
                    error="Transaction reverted",
                    receipt=receipt,
                )
                
        except ContractLogicError as e:
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=f"Contract logic error: {e}"
            )
        except Exception as e:
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=str(e)
            )
    
    async def _execute_v3_swap(
        self,
        pool: PoolInfo,
        token_in: str,
        token_out: str,
        amount_in: int,
        min_amount_out: int,
        gas_price: int,
    ) -> TransactionResult:
        """Execute a V3 swap."""
        router_address = self._get_router_address(pool)
        router = self._get_router_contract(router_address)
        
        fee = int(pool.fee * 1_000_000)
        
        deadline = int(time.time()) + self.DEFAULT_DEADLINE_MINUTES * 60
        
        nonce = self.wallet.get_next_nonce()
        
        try:
            params = {
                'tokenIn': Web3.to_checksum_address(token_in),
                'tokenOut': Web3.to_checksum_address(token_out),
                'fee': fee,
                'recipient': self.wallet.address,
                'deadline': deadline,
                'amountIn': amount_in,
                'amountOutMinimum': min_amount_out,
                'sqrtPriceLimitX96': 0,
            }
            
            tx = router.functions.exactInputSingle(params).build_transaction({
                'from': self.wallet.address,
                'nonce': nonce,
                'gas': self.MAX_GAS_V3,
                'gasPrice': int(gas_price * self.gas_multiplier),
                'chainId': self.chain_id,
            })
            
            gas_estimate = await self._estimate_gas(tx)
            tx['gas'] = int(gas_estimate * self.gas_multiplier)
            
            signed_tx = self.wallet.sign_transaction(tx)
            
            tx_hash = await self.wallet.send_transaction(signed_tx)
            logger.info(f"V3 swap sent: {tx_hash}")
            
            receipt = await self.wallet.wait_for_transaction(tx_hash)
            
            if receipt['status'] == 1:
                return TransactionResult(
                    status=TransactionStatus.SUCCESS,
                    tx_hash=tx_hash,
                    gas_used=receipt['gasUsed'],
                    gas_price=receipt.get('effectiveGasPrice', gas_price),
                    receipt=receipt,
                )
            else:
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    tx_hash=tx_hash,
                    error="Transaction reverted",
                    receipt=receipt,
                )
                
        except ContractLogicError as e:
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=f"Contract logic error: {e}"
            )
        except Exception as e:
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=str(e)
            )
    
    async def _ensure_approval(
        self,
        token_address: str,
        pool: PoolInfo,
        amount: int,
        gas_price: int,
    ) -> bool:
        """Ensure token is approved for router."""
        router_address = self._get_router_address(pool)
        
        has_allowance = await self.wallet.check_allowance(
            token_address,
            router_address,
            amount
        )
        
        if has_allowance:
            return True
        
        logger.info(f"Approving {token_address} for {pool.dex}")
        
        try:
            nonce = self.wallet.get_next_nonce()
            
            tx = self.wallet.build_approval_tx(
                token_address=token_address,
                spender_address=router_address,
                amount=amount,
                nonce=nonce,
                gas_price=int(gas_price * self.gas_multiplier),
            )
            
            signed_tx = self.wallet.sign_transaction(tx)
            tx_hash = await self.wallet.send_transaction(signed_tx)
            
            receipt = await self.wallet.wait_for_transaction(tx_hash)
            
            if receipt['status'] == 1:
                logger.info(f"Approval successful: {tx_hash}")
                return True
            else:
                logger.error(f"Approval failed: {tx_hash}")
                return False
                
        except Exception as e:
            logger.error(f"Approval error: {e}")
            return False
    
    def _get_router_address(self, pool: PoolInfo) -> str:
        """Get router address for a pool."""
        from ..config import config_manager
        
        dex_config = config_manager.get_enabled_dexes(pool.chain).get(pool.dex)
        if not dex_config:
            raise ValueError(f"No config for DEX: {pool.dex}")
        
        return dex_config['router']
    
    def _get_router_contract(self, router_address: str):
        """Get or create router contract instance."""
        router_address = Web3.to_checksum_address(router_address)
        
        if router_address not in self._router_contracts:
            self._router_contracts[router_address] = self.w3.eth.contract(
                address=router_address,
                abi=UNISWAP_V2_ROUTER_ABI
            )
        
        return self._router_contracts[router_address]
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(Exception),
    )
    async def _get_gas_price(self) -> int:
        """Get current gas price with retry."""
        return await asyncio.to_thread(lambda: self.w3.eth.gas_price)
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(Exception),
    )
    async def _estimate_gas(self, tx: dict) -> int:
        """Estimate gas for transaction with retry."""
        return await asyncio.to_thread(
            self.w3.eth.estimate_gas, tx
        )
    
    def calculate_profit(
        self,
        amount_in: int,
        amount_out: int,
        gas_used: int,
        gas_price: int,
        decimals: int,
        token_symbol: str,
    ) -> Decimal:
        """Calculate actual profit from trade."""
        profit_raw = amount_out - amount_in
        profit_token = Decimal(str(profit_raw)) / Decimal(str(10 ** decimals))
        
        gas_cost_wei = gas_used * gas_price
        gas_cost_eth = Decimal(str(self.w3.from_wei(gas_cost_wei, 'ether')))
        
        stable_tokens = {'USDC', 'USDT', 'USDbC', 'DAI', 'BUSD'}
        
        if token_symbol in stable_tokens:
            return profit_token
        elif token_symbol in {'WETH', 'ETH'}:
            return profit_token * Decimal('3500')
        elif token_symbol in {'WBNB', 'BNB'}:
            return profit_token * Decimal('600')
        
        return profit_token


class MultiSwapExecutor:
    """Executor for multi-hop swaps and complex arbitrage paths."""
    
    def __init__(self, executor: TradeExecutor):
        self.executor = executor
    
    async def execute_multi_hop_swap(
        self,
        pools: list[PoolInfo],
        amounts: list[int],
        gas_price: int,
    ) -> TransactionResult:
        """Execute a multi-hop swap across multiple pools."""
        if len(pools) != len(amounts):
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error="Pools and amounts length mismatch"
            )
        
        if not pools:
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error="No pools provided"
            )
        
        try:
            # Get the input token (token0 of first pool)
            input_token = pools[0].token0_address
            output_token = pools[-1].token1_address
            
            # For triangular arbitrage, input_token should equal output_token
            # For multi-hop, they can be different
            
            if self.executor.dry_run:
                logger.info(
                    f"[DRY-RUN] Multi-hop swap: {len(pools)} pools | "
                    f"Input: {input_token[:10]}... | Output: {output_token[:10]}..."
                )
                return TransactionResult(
                    status=TransactionStatus.SUCCESS,
                    tx_hash="0x" + "0" * 64,  # Fake hash for dry-run
                    gas_used=300000 * len(pools),  # Estimate
                    gas_price=gas_price,
                    actual_profit=Decimal("10"),  # Placeholder
                )
            
            # Real execution - approve tokens first
            w3 = self.executor.w3
            wallet = self.executor.wallet
            
            # Get router contract for first pool
            router_address = pools[0].router_address
            router_abi = UNISWAP_V2_ROUTER_ABI if pools[0].dex_type == DEXType.V2 else UNISWAP_V3_QUOTER_ABI
            router = w3.eth.contract(
                address=Web3.to_checksum_address(router_address),
                abi=router_abi
            )
            
            # Build swap path
            path = []
            for pool in pools:
                if not path:
                    path.append(Web3.to_checksum_address(pool.token0_address))
                path.append(Web3.to_checksum_address(pool.token1_address))
            
            amount_in = amounts[0]
            
            # Approve input token
            token_contract = w3.eth.contract(
                address=Web3.to_checksum_address(input_token),
                abi=ERC20_ABI
            )
            
            # Check current allowance
            allowance = await asyncio.to_thread(
                lambda: token_contract.functions.allowance(
                    wallet.address,
                    router_address
                ).call()
            )
            
            if allowance < amount_in:
                logger.info(f"Approving token {input_token[:10]}...")
                nonce = await wallet.get_next_nonce()
                approve_tx = await asyncio.to_thread(
                    lambda: token_contract.functions.approve(
                        router_address,
                        amount_in
                    ).build_transaction({
                        'from': wallet.address,
                        'gas': self.executor.APPROVAL_GAS,
                        'gasPrice': gas_price,
                        'nonce': nonce,
                        'chainId': self.executor.chain_id,
                    })
                )
                
                signed = wallet.sign_transaction(approve_tx)
                tx_hash = await asyncio.to_thread(
                    lambda: w3.eth.send_raw_transaction(signed.rawTransaction)
                )
                
                receipt = await asyncio.to_thread(
                    lambda: w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
                )
                
                if receipt['status'] != 1:
                    return TransactionResult(
                        status=TransactionStatus.FAILED,
                        error="Token approval failed"
                    )
            
            # Execute multi-hop swap
            deadline = int(time.time()) + (self.executor.DEFAULT_DEADLINE_MINUTES * 60)
            
            # Get expected output
            try:
                amounts_out = await asyncio.to_thread(
                    lambda: router.functions.getAmountsOut(amount_in, path).call()
                )
                expected_output = amounts_out[-1]
            except Exception as e:
                logger.error(f"Failed to get amounts out: {e}")
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    error=f"Failed to calculate output: {str(e)}"
                )
            
            # Apply slippage
            min_output = int(expected_output * (1 - self.executor.slippage_tolerance))
            
            # Build swap transaction
            nonce = await wallet.get_next_nonce()
            swap_tx = await asyncio.to_thread(
                lambda: router.functions.swapExactTokensForTokens(
                    amount_in,
                    min_output,
                    path,
                    wallet.address,
                    deadline
                ).build_transaction({
                    'from': wallet.address,
                    'gas': self.executor.MAX_GAS_V2 * len(pools),
                    'gasPrice': gas_price,
                    'nonce': nonce,
                    'chainId': self.executor.chain_id,
                })
            )
            
            # Estimate gas
            gas_estimate = await self.executor._estimate_gas(swap_tx)
            swap_tx['gas'] = int(gas_estimate * self.executor.gas_multiplier)
            
            # Sign and send
            signed = wallet.sign_transaction(swap_tx)
            tx_hash = await asyncio.to_thread(
                lambda: w3.eth.send_raw_transaction(signed.rawTransaction)
            )
            
            logger.info(f"Multi-hop swap sent: {tx_hash.hex()}")
            
            # Wait for receipt
            receipt = await asyncio.to_thread(
                lambda: w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
            )
            
            if receipt['status'] == 1:
                # Calculate profit
                actual_profit = await self.executor._calculate_profit(
                    amount_in,
                    expected_output,
                    receipt['gasUsed'],
                    gas_price,
                    18,  # Assume 18 decimals for output token
                    "TOKEN"  # Placeholder
                )
                
                return TransactionResult(
                    status=TransactionStatus.SUCCESS,
                    tx_hash=tx_hash.hex(),
                    gas_used=receipt['gasUsed'],
                    gas_price=gas_price,
                    actual_profit=actual_profit,
                    receipt=dict(receipt)
                )
            else:
                return TransactionResult(
                    status=TransactionStatus.FAILED,
                    tx_hash=tx_hash.hex(),
                    error="Transaction reverted",
                    receipt=dict(receipt)
                )
                
        except ContractLogicError as e:
            logger.error(f"Contract logic error in multi-hop: {e}")
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=f"Contract error: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Multi-hop swap failed: {e}")
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error=str(e)
            )
    
    async def execute_atomic_multi_swap(
        self,
        pools: list[PoolInfo],
        amounts: list[int],
        use_flash_loan: bool = False,
        flash_loan_amount: Optional[int] = None,
    ) -> TransactionResult:
        """
        Execute atomic multi-hop swap (all succeed or all fail).
        Uses smart contract for atomic execution.
        """
        if use_flash_loan and flash_loan_amount:
            # Use flash loan contract for atomic execution
            from flashloans import FlashLoanManager
            
            # Implementation would use the FlashLoanManager
            # to execute everything in one atomic transaction
            logger.info("Atomic execution with flash loan not yet fully implemented")
            return TransactionResult(
                status=TransactionStatus.FAILED,
                error="Atomic flash loan execution coming soon"
            )
        
        # Regular multi-hop (not fully atomic but sequential)
        return await self.execute_multi_hop_swap(pools, amounts, await self.executor._get_gas_price())
