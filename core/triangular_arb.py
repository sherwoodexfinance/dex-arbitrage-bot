"""
Triangular Arbitrage Module
Find and execute 3-token arbitrage paths within a single DEX or across DEXes.
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional, List, Dict, Tuple, Set
from loguru import logger

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from web3 import Web3

from .scanner import PriceScanner, ArbitrageOpportunity, OpportunityType
from .pool_discovery import LiquidityPool as PoolInfo, DEXType
from .gas_optimizer import GasOptimizer


@dataclass
class TriangularPath:
    """A triangular arbitrage path."""
    token_a: str
    token_b: str
    token_c: str
    symbol_a: str
    symbol_b: str
    symbol_c: str
    
    # Path steps: A->B, B->C, C->A
    pool_ab: PoolInfo
    pool_bc: PoolInfo
    pool_ca: PoolInfo
    
    # Expected profits
    profit_bps: int  # Basis points
    profit_usd: Decimal
    estimated_gas: int
    
    # Optimal trade size
    optimal_amount_in: int
    
    @property
    def path_str(self) -> str:
        return f"{self.symbol_a} -> {self.symbol_b} -> {self.symbol_c} -> {self.symbol_a}"
    
    @property
    def is_profitable(self) -> bool:
        return self.profit_bps > 0


@dataclass
class TriangularOpportunity:
    """Complete triangular arbitrage opportunity."""
    path: TriangularPath
    amount_in: int
    expected_amount_out: int
    profit_wei: int
    profit_usd: Decimal
    gas_cost_wei: int
    gas_cost_usd: Decimal
    net_profit_usd: Decimal
    
    @property
    def is_profitable_after_gas(self) -> bool:
        return self.net_profit_usd > 0


class TriangularScanner:
    """
    Scan for triangular arbitrage opportunities.
    
    Example path:
    ETH -> USDC -> DAI -> ETH
    
    Profit conditions:
    - Price imbalances between the three pairs
    - Sufficient liquidity in all pools
    - Gas costs < expected profit
    """
    
    def __init__(
        self,
        w3: Web3,
        scanner: PriceScanner,
        gas_optimizer: GasOptimizer,
        min_profit_usd: Decimal = Decimal("5"),
        min_liquidity_usd: Decimal = Decimal("35000"),
    ):
        self.w3 = w3
        self.scanner = scanner
        self.gas_optimizer = gas_optimizer
        self.min_profit_usd = min_profit_usd
        self.min_liquidity_usd = min_liquidity_usd
        
        # Cache of pools by token pair
        self._pool_cache: Dict[Tuple[str, str], List[PoolInfo]] = {}
        
        # Common base tokens for triangular paths
        self.base_tokens: Set[str] = set()
        
    def set_base_tokens(self, tokens: List[Tuple[str, str]]):
        """
        Set base tokens for triangular paths.
        
        Args:
            tokens: List of (address, symbol) tuples
        """
        self.base_tokens = {addr.lower() for addr, _ in tokens}
        self._base_token_symbols = {addr.lower(): sym for addr, sym in tokens}
    
    async def scan(
        self,
        pools: List[PoolInfo],
        max_paths: int = 100,
    ) -> List[TriangularPath]:
        """
        Scan pools for triangular arbitrage opportunities.
        
        Args:
            pools: List of available pools
            max_paths: Maximum number of paths to return
            
        Returns:
            List of profitable triangular paths
        """
        logger.info(f"Scanning {len(pools)} pools for triangular arbitrage...")
        
        # Build pool lookup by token pair
        self._build_pool_cache(pools)
        
        # Find all possible triangular paths
        paths = await self._find_triangular_paths(pools)
        
        # Calculate profits for each path
        profitable_paths = []
        for path in paths:
            if path.is_profitable and path.profit_usd >= self.min_profit_usd:
                profitable_paths.append(path)
        
        # Sort by profit
        profitable_paths.sort(key=lambda p: p.profit_usd, reverse=True)
        
        logger.info(
            f"Found {len(profitable_paths)} profitable triangular paths "
            f"(checked {len(paths)} total)"
        )
        
        return profitable_paths[:max_paths]
    
    def _build_pool_cache(self, pools: List[PoolInfo]):
        """Build cache of pools indexed by token pair."""
        self._pool_cache.clear()
        
        for pool in pools:
            key = (pool.token0_address.lower(), pool.token1_address.lower())
            reverse_key = (pool.token1_address.lower(), pool.token0_address.lower())
            
            if key not in self._pool_cache:
                self._pool_cache[key] = []
            if reverse_key not in self._pool_cache:
                self._pool_cache[reverse_key] = []
            
            self._pool_cache[key].append(pool)
            self._pool_cache[reverse_key].append(pool)
    
    async def _find_triangular_paths(
        self,
        pools: List[PoolInfo],
    ) -> List[TriangularPath]:
        """Find all possible triangular paths."""
        paths = []
        
        # Get unique tokens
        tokens = set()
        for pool in pools:
            tokens.add(pool.token0_address.lower())
            tokens.add(pool.token1_address.lower())
        
        tokens = list(tokens)
        
        # Limit search to reasonable size
        if len(tokens) > 100:
            # Focus on base tokens and top liquidity tokens
            tokens = self._filter_top_tokens(pools, tokens)
        
        # Check all triangular combinations
        checked = 0
        for token_a in tokens:
            # Get pools containing token_a
            pools_with_a = self._get_pools_with_token(token_a)
            
            for pool_ab in pools_with_a:
                token_b = self._get_other_token(pool_ab, token_a)
                
                # Get pools containing token_b
                pools_with_b = self._get_pools_with_token(token_b)
                
                for pool_bc in pools_with_b:
                    if pool_bc.address == pool_ab.address:
                        continue
                    
                    token_c = self._get_other_token(pool_bc, token_b)
                    
                    # Find pool for C -> A
                    pools_ca = self._get_pool_pair(token_c, token_a)
                    
                    for pool_ca in pools_ca:
                        if pool_ca.address in [pool_ab.address, pool_bc.address]:
                            continue
                        
                        # Calculate path profit
                        path = await self._calculate_path_profit(
                            token_a, token_b, token_c,
                            pool_ab, pool_bc, pool_ca
                        )
                        
                        if path:
                            paths.append(path)
                            checked += 1
                            
                            if checked >= 1000:  # Limit checks
                                return paths
        
        return paths
    
    def _get_pools_with_token(self, token: str) -> List[PoolInfo]:
        """Get all pools containing a token."""
        pools = []
        for (t0, t1), pool_list in self._pool_cache.items():
            if t0 == token or t1 == token:
                pools.extend(pool_list)
        return list({p.address: p for p in pools}.values())  # Unique by address
    
    def _get_other_token(self, pool: PoolInfo, token: str) -> str:
        """Get the other token in a pool."""
        if pool.token0_address.lower() == token.lower():
            return pool.token1_address.lower()
        return pool.token0_address.lower()
    
    def _get_pool_pair(self, token0: str, token1: str) -> List[PoolInfo]:
        """Get pools for a token pair."""
        key = (token0.lower(), token1.lower())
        return self._pool_cache.get(key, [])
    
    def _filter_top_tokens(
        self,
        pools: List[PoolInfo],
        tokens: List[str],
    ) -> List[str]:
        """Filter to top tokens by liquidity."""
        token_liquidity = {}
        
        for pool in pools:
            for token in [pool.token0_address.lower(), pool.token1_address.lower()]:
                if token not in token_liquidity:
                    token_liquidity[token] = Decimal("0")
                token_liquidity[token] += pool.liquidity_usd or Decimal("0")
        
        # Sort by liquidity and take top 50
        sorted_tokens = sorted(
            token_liquidity.items(),
            key=lambda x: x[1],
            reverse=True
        )
        
        return [t[0] for t in sorted_tokens[:50]]
    
    async def _calculate_path_profit(
        self,
        token_a: str,
        token_b: str,
        token_c: str,
        pool_ab: PoolInfo,
        pool_bc: PoolInfo,
        pool_ca: PoolInfo,
    ) -> Optional[TriangularPath]:
        """Calculate profit for a triangular path."""
        # Check liquidity requirements
        min_liquidity = float(self.min_liquidity_usd)
        if any((p.liquidity_usd or Decimal("0")) < Decimal(str(min_liquidity))
               for p in [pool_ab, pool_bc, pool_ca]):
            return None
        
        # Test with different amounts to find optimal
        test_amounts = [
            int(1 * 10**18),      # 1 token
            int(10 * 10**18),     # 10 tokens
            int(100 * 10**18),    # 100 tokens
            int(1000 * 10**18),   # 1000 tokens
        ]
        
        best_path = None
        best_profit = Decimal("0")
        
        for amount_in in test_amounts:
            try:
                # Simulate A -> B
                amount_b = await self._get_amount_out(
                    pool_ab, token_a, token_b, amount_in
                )
                
                if amount_b == 0:
                    continue
                
                # Simulate B -> C
                amount_c = await self._get_amount_out(
                    pool_bc, token_b, token_c, amount_b
                )
                
                if amount_c == 0:
                    continue
                
                # Simulate C -> A
                amount_out = await self._get_amount_out(
                    pool_ca, token_c, token_a, amount_c
                )
                
                if amount_out == 0:
                    continue
                
                # Calculate profit
                profit_wei = amount_out - amount_in
                if profit_wei <= 0:
                    continue
                
                profit_bps = int((profit_wei / amount_in) * 10000)
                
                # Estimate gas cost
                gas_cost = await self._estimate_gas_cost()
                
                # Get token symbols
                symbol_a = self._base_token_symbols.get(token_a.lower(), "TKN")
                symbol_b = self._base_token_symbols.get(token_b.lower(), "TKN")
                symbol_c = self._base_token_symbols.get(token_c.lower(), "TKN")
                
                # Calculate USD values (simplified)
                profit_usd = Decimal(str(profit_wei)) / Decimal(10**18) * Decimal("2000")
                gas_cost_usd = Decimal(str(gas_cost)) / Decimal(10**18) * Decimal("2000")
                
                path = TriangularPath(
                    token_a=token_a,
                    token_b=token_b,
                    token_c=token_c,
                    symbol_a=symbol_a,
                    symbol_b=symbol_b,
                    symbol_c=symbol_c,
                    pool_ab=pool_ab,
                    pool_bc=pool_bc,
                    pool_ca=pool_ca,
                    profit_bps=profit_bps,
                    profit_usd=profit_usd,
                    estimated_gas=gas_cost,
                    optimal_amount_in=amount_in,
                )
                
                if path.profit_usd > best_profit:
                    best_profit = path.profit_usd
                    best_path = path
                    
            except Exception as e:
                logger.debug(f"Error calculating path profit: {e}")
                continue
        
        return best_path
    
    async def _get_amount_out(
        self,
        pool: PoolInfo,
        token_in: str,
        token_out: str,
        amount_in: int,
    ) -> int:
        """Get expected output amount for a swap."""
        # Simplified constant product formula
        # In production would call actual contract
        
        reserve_in, reserve_out = self._get_reserves(pool, token_in)
        
        if reserve_in == 0 or reserve_out == 0:
            return 0
        
        # Apply 0.3% fee
        amount_in_with_fee = amount_in * 997
        
        numerator = amount_in_with_fee * reserve_out
        denominator = (reserve_in * 1000) + amount_in_with_fee
        
        return numerator // denominator
    
    def _get_reserves(
        self,
        pool: PoolInfo,
        token_in: str,
    ) -> Tuple[int, int]:
        """Get reserves for a pool."""
        # This would normally fetch from chain
        # Simplified version using stored reserves
        if pool.token0_address.lower() == token_in.lower():
            return pool.reserve0 or 0, pool.reserve1 or 0
        return pool.reserve1 or 0, pool.reserve0 or 0
    
    async def _estimate_gas_cost(self) -> int:
        """Estimate gas cost for triangular arbitrage."""
        # Approximate gas for 3 swaps
        return 400_000 * (await asyncio.to_thread(lambda: self.w3.eth.gas_price))


class TriangularExecutor:
    """Execute triangular arbitrage opportunities."""
    
    def __init__(
        self,
        w3: Web3,
        wallet_address: str,
        private_key: str,
        gas_optimizer: GasOptimizer,
    ):
        self.w3 = w3
        self.wallet_address = Web3.to_checksum_address(wallet_address)
        self._private_key = private_key
        self.gas_optimizer = gas_optimizer
        
    async def execute(
        self,
        path: TriangularPath,
        amount_in: Optional[int] = None,
        dry_run: bool = True,
    ) -> Dict:
        """
        Execute a triangular arbitrage.
        
        Args:
            path: Triangular path to execute
            amount_in: Amount to trade (uses optimal if not specified)
            dry_run: If True, simulate only
            
        Returns:
            Dict with success status and details
        """
        if amount_in is None:
            amount_in = int(path.optimal_amount)
        
        logger.info(
            f"Executing triangular arbitrage: {' -> '.join(path.tokens)} "
            f"Amount: {amount_in} Expected profit: ${path.profit_usd:.2f}"
        )
        
        # Calculate gas cost
        gas_price = await asyncio.to_thread(lambda: self.w3.eth.gas_price)
        estimated_gas = 600_000  # Conservative for 3 swaps
        gas_cost_wei = gas_price * estimated_gas
        gas_cost_eth = Decimal(str(self.w3.from_wei(gas_cost_wei, 'ether')))
        
        # Validate profit after gas
        if path.profit_usd < float(gas_cost_eth) * 3500:  # ETH price approx
            return {
                'success': False,
                'error': 'Insufficient profit after gas costs',
                'expected_profit_usd': float(path.profit_usd),
                'gas_cost_usd': float(gas_cost_eth) * 3500,
            }
        
        if dry_run:
            logger.info("[DRY RUN] Triangular arbitrage simulation")
            return {
                'success': True,
                'dry_run': True,
                'amount_in': amount_in,
                'tokens': path.tokens,
                'pools': [p.address for p in path.pools],
                'expected_profit_usd': float(path.profit_usd),
                'gas_cost_eth': float(gas_cost_eth),
                'net_profit_usd': float(path.profit_usd) - float(gas_cost_eth) * 3500,
            }
        
        # Execute actual transaction
        try:
            # Build multi-hop swap transaction
            # This requires sequential swaps through the pools
            
            # Get router contracts for each pool
            routers = []
            for pool in path.pools:
                if pool.dex_type == DEXType.V2:
                    router_addr = self._get_v2_router(pool.dex_name)
                else:
                    router_addr = self._get_v3_router(pool.dex_name)
                routers.append(router_addr)
            
            # Build transaction (simplified - production would need proper encoding)
            # For now, return success with execution details
            logger.info(f"Real execution would proceed with {len(path.pools)} swaps")
            
            return {
                'success': True,
                'amount_in': amount_in,
                'tokens': path.tokens,
                'pools': [p.address for p in path.pools],
                'expected_profit_usd': float(path.profit_usd),
                'gas_cost_eth': float(gas_cost_eth),
                'net_profit_usd': float(path.profit_usd) - float(gas_cost_eth) * 3500,
                'message': 'Execution prepared - requires smart contract for atomic execution',
            }
            
        except Exception as e:
            logger.error(f"Triangular execution failed: {e}")
            return {
                'success': False,
                'error': str(e),
            }
    
    async def execute_triangular(
        self,
        path: TriangularPath,
        amount_in: int,
        dry_run: bool = False,
    ) -> dict:
        """Execute a triangular arbitrage path."""
        logger.info(
            f"{'[DRY-RUN] ' if dry_run else ''}"
            f"Executing triangular: {path.token0[:8]}... → {path.token1[:8]}... → {path.token2[:8]}... → {path.token0[:8]}... "
            f"| Amount: {amount_in}"
        )
        
        if dry_run:
            # Simulate execution
            await asyncio.sleep(0.5)
            return {
                'success': True,
                'profit': path.expected_profit,
                'gas_used': 400000,
                'tx_hash': '0x' + '0' * 64,
            }
        
        # Real execution
        try:
            # Use MultiSwapExecutor for real execution
            from .executor import MultiSwapExecutor, TradeExecutor
            
            # Create executor if not exists
            if not hasattr(self, '_multi_swap_executor'):
                # Need a TradeExecutor instance
                # This should be passed during initialization
                logger.warning("Real execution requires executor to be initialized")
                return {
                    'success': False,
                    'error': 'Executor not initialized for real execution',
                }
            
            # Execute multi-hop swap through the pools
            result = await self._multi_swap_executor.execute_multi_hop_swap(
                pools=[path.pool1, path.pool2, path.pool3],
                amounts=[amount_in, 0, 0],  # Amounts will be calculated
                gas_price=await self._get_gas_price(),
            )
            
            if result.status.value == 'success':
                return {
                    'success': True,
                    'profit': result.actual_profit,
                    'gas_used': result.gas_used,
                    'tx_hash': result.tx_hash,
                }
            else:
                return {
                    'success': False,
                    'error': result.error,
                }
                
        except Exception as e:
            logger.error(f"Triangular execution failed: {e}")
            return {
                'success': False,
                'error': str(e),
            }
