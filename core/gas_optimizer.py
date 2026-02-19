"""
Gas Optimization Module
EIP-1559 optimization, batch transactions, and gas estimation.
"""

import asyncio
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Optional, List, Dict, Tuple
import time

from web3 import Web3
from eth_account.account import Account
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))


@dataclass
class GasEstimate:
    """Gas cost estimate."""
    gas_limit: int
    gas_price: int  # Legacy
    max_fee_per_gas: int  # EIP-1559
    max_priority_fee_per_gas: int
    estimated_cost_wei: int
    estimated_cost_gwei: Decimal
    estimated_cost_usd: Decimal


@dataclass
class EIP1559Fees:
    """EIP-1559 fee parameters."""
    max_fee_per_gas: int
    max_priority_fee_per_gas: int
    base_fee: int


class GasOptimizer:
    """
    Optimizes gas costs for arbitrage transactions.
    
    Features:
    - EIP-1559 fee optimization
    - Gas price prediction
    - Batch transaction building
    - Cost estimation
    """
    
    # Native token prices (would normally use oracle)
    NATIVE_PRICES = {
        8453: Decimal("1"),  # ETH on BASE (approximate)
        56: Decimal("600"),  # BNB price
        1: Decimal("3000"),  # ETH price
    }
    
    # Gas limits for common operations
    GAS_LIMITS = {
        'simple_transfer': 21_000,
        'erc20_transfer': 65_000,
        'swap': 150_000,
        'flash_loan': 500_000,
        'multi_swap': 300_000,
        'triangular_arb': 400_000,
    }
    
    def __init__(self, w3: Web3, chain_id: Optional[int] = None):
        self.w3 = w3
        self.chain_id = chain_id or w3.eth.chain_id
        
    async def get_optimal_gas_price(self) -> Tuple[int, int]:
        """
        Get optimal gas price using EIP-1559 if supported.
        
        Returns:
            Tuple of (max_fee_per_gas, max_priority_fee_per_gas)
        """
        try:
            # Get latest block
            block = await asyncio.to_thread(
                self.w3.eth.get_block,
                'latest'
            )
            
            base_fee = block.get('baseFeePerGas', 0)
            
            if base_fee > 0:
                # EIP-1559 is active
                # Get pending transactions to estimate priority fee
                pending_block = await asyncio.to_thread(
                    self.w3.eth.get_block,
                    'pending'
                )
                
                # Calculate priority fee based on network congestion
                # Higher during congestion, lower during quiet periods
                gas_used_ratio = block['gasUsed'] / block['gasLimit']
                
                if gas_used_ratio > 0.9:
                    # High congestion - use higher priority fee
                    priority_fee = int(base_fee * 0.15)
                elif gas_used_ratio > 0.7:
                    # Medium congestion
                    priority_fee = int(base_fee * 0.10)
                else:
                    # Low congestion
                    priority_fee = int(base_fee * 0.05)
                
                # Ensure minimum priority fee
                priority_fee = max(priority_fee, 1_000_000_000)  # 1 Gwei
                
                # Max fee = base fee * 2 + priority fee (for up to 100% base fee increase)
                max_fee = base_fee * 2 + priority_fee
                
                return max_fee, priority_fee
            else:
                # Legacy gas pricing
                gas_price = await asyncio.to_thread(lambda: self.w3.eth.gas_price)
                return gas_price, 0
                
        except Exception as e:
            logger.error(f"Failed to get gas price: {e}")
            # Fallback to standard gas price
            gas_price = await asyncio.to_thread(lambda: self.w3.eth.gas_price)
            return gas_price, 0
    
    def estimate_gas_cost(
        self,
        operation: str,
        gas_price: Optional[int] = None,
        max_fee: Optional[int] = None,
        priority_fee: Optional[int] = None,
    ) -> GasEstimate:
        """
        Estimate gas cost for an operation.
        
        Args:
            operation: Type of operation (swap, transfer, etc.)
            gas_price: Legacy gas price
            max_fee: EIP-1559 max fee
            priority_fee: EIP-1559 priority fee
            
        Returns:
            GasEstimate with cost breakdown
        """
        gas_limit = self.GAS_LIMITS.get(operation, 200_000)
        
        if max_fee and priority_fee:
            # EIP-1559
            effective_gas_price = max_fee
            estimated_cost = gas_limit * effective_gas_price
        else:
            # Legacy
            effective_gas_price = gas_price or self.w3.eth.gas_price
            estimated_cost = gas_limit * effective_gas_price
        
        # Convert to gwei
        cost_gwei = Decimal(estimated_cost) / Decimal(10**9)
        
        # Estimate USD cost
        native_price = self.NATIVE_PRICES.get(self.chain_id, Decimal("1"))
        cost_usd = Decimal(estimated_cost) / Decimal(10**18) * native_price
        
        return GasEstimate(
            gas_limit=gas_limit,
            gas_price=gas_price or effective_gas_price,
            max_fee_per_gas=max_fee or 0,
            max_priority_fee_per_gas=priority_fee or 0,
            estimated_cost_wei=estimated_cost,
            estimated_cost_gwei=cost_gwei,
            estimated_cost_usd=cost_usd,
        )
    
    def calculate_profitability(
        self,
        expected_profit_wei: int,
        operation: str,
        gas_price: Optional[int] = None,
        max_fee: Optional[int] = None,
        priority_fee: Optional[int] = None,
    ) -> Tuple[bool, Decimal]:
        """
        Check if operation is profitable after gas costs.
        
        Args:
            expected_profit_wei: Expected profit in wei
            operation: Operation type
            gas_price, max_fee, priority_fee: Gas parameters
            
        Returns:
            Tuple of (is_profitable, net_profit_usd)
        """
        estimate = self.estimate_gas_cost(
            operation,
            gas_price,
            max_fee,
            priority_fee
        )
        
        net_profit_wei = expected_profit_wei - estimate.estimated_cost_wei
        is_profitable = net_profit_wei > 0
        
        native_price = self.NATIVE_PRICES.get(self.chain_id, Decimal("1"))
        net_profit_usd = Decimal(net_profit_wei) / Decimal(10**18) * native_price
        
        return is_profitable, net_profit_usd
    
    async def wait_for_low_gas(self, target_gwei: int, timeout: int = 600) -> bool:
        """
        Wait for gas price to drop below target.
        
        Args:
            target_gwei: Target gas price in gwei
            timeout: Maximum wait time in seconds
            
        Returns:
            True if gas dropped, False if timeout
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            max_fee, priority_fee = await self.get_optimal_gas_price()
            current_gwei = max_fee / 10**9
            
            if current_gwei <= target_gwei:
                logger.info(f"Gas price dropped to {current_gwei:.2f} gwei")
                return True
            
            logger.debug(f"Waiting for gas to drop. Current: {current_gwei:.2f} gwei")
            await asyncio.sleep(12)  # Wait one block
        
        return False
    
    def optimize_transaction_params(
        self,
        operation: str,
        deadline_blocks: int = 10,
    ) -> Dict[str, int]:
        """
        Get optimized transaction parameters.
        
        Returns dict with:
        - gas: Gas limit
        - maxFeePerGas: EIP-1559 max fee
        - maxPriorityFeePerGas: EIP-1559 priority fee
        - Or gasPrice for legacy chains
        """
        max_fee, priority_fee = asyncio.get_event_loop().run_until_complete(
            self.get_optimal_gas_price()
        )
        
        gas_limit = self.GAS_LIMITS.get(operation, 200_000)
        
        # Add buffer to gas limit (20%)
        gas_limit = int(gas_limit * 1.2)
        
        if priority_fee > 0:
            # EIP-1559
            return {
                'gas': gas_limit,
                'maxFeePerGas': max_fee,
                'maxPriorityFeePerGas': priority_fee,
            }
        else:
            # Legacy
            return {
                'gas': gas_limit,
                'gasPrice': max_fee,
            }


class BatchTransactionBuilder:
    """
    Build batch transactions for gas optimization.
    
    Executes multiple operations in a single transaction.
    """
    
    def __init__(self, w3: Web3, multicall_address: Optional[str] = None):
        self.w3 = w3
        self.multicall_address = multicall_address
        self._calls: List[Tuple[str, bytes]] = []
        
    def add_call(self, target: str, data: bytes) -> 'BatchTransactionBuilder':
        """Add a call to the batch."""
        self._calls.append((target, data))
        return self
    
    def add_swap(
        self,
        router: str,
        path: List[str],
        amount_in: int,
        amount_out_min: int,
    ) -> 'BatchTransactionBuilder':
        """Add a swap to the batch."""
        # Encode swap function
        # This is simplified - would use proper ABI encoding
        swap_data = b''  # Encode swapExactTokensForTokens
        self.add_call(router, swap_data)
        return self
    
    def build(self) -> Tuple[str, bytes]:
        """
        Build the batch transaction.
        
        Returns:
            Tuple of (target_address, calldata)
        """
        if not self._calls:
            raise ValueError("No calls added to batch")
        
        if len(self._calls) == 1:
            # Single call, no need for batch
            return self._calls[0]
        
        # Use Multicall for multiple calls
        if not self.multicall_address:
            raise ValueError("Multicall address required for batching")
        
        # Encode multicall
        multicall_data = b''  # Encode aggregate call
        return self.multicall_address, multicall_data
    
    def clear(self):
        """Clear all calls."""
        self._calls = []


class GasTracker:
    """Track gas costs over time for analysis."""
    
    def __init__(self):
        self._records: List[Dict] = []
        
    def record(
        self,
        operation: str,
        gas_used: int,
        gas_price: int,
        cost_usd: Decimal,
        profit_usd: Decimal,
        success: bool,
    ):
        """Record a gas usage."""
        self._records.append({
            'timestamp': time.time(),
            'operation': operation,
            'gas_used': gas_used,
            'gas_price': gas_price,
            'cost_usd': float(cost_usd),
            'profit_usd': float(profit_usd),
            'success': success,
        })
    
    def get_stats(self, hours: int = 24) -> Dict:
        """Get gas statistics for the past N hours."""
        cutoff = time.time() - (hours * 3600)
        recent = [r for r in self._records if r['timestamp'] >= cutoff]
        
        if not recent:
            return {}
        
        total_gas = sum(r['gas_used'] for r in recent)
        total_cost = sum(r['cost_usd'] for r in recent)
        total_profit = sum(r['profit_usd'] for r in recent)
        success_rate = sum(1 for r in recent if r['success']) / len(recent)
        
        return {
            'total_transactions': len(recent),
            'total_gas_used': total_gas,
            'total_cost_usd': total_cost,
            'total_profit_usd': total_profit,
            'net_profit_usd': total_profit - total_cost,
            'success_rate': success_rate,
            'avg_gas_per_tx': total_gas / len(recent),
        }
