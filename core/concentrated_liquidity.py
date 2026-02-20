"""
Concentrated Liquidity Detector
Identifies arbitrage opportunities in Uniswap V3 concentrated liquidity pools.

Key insight: When price approaches range boundary, liquidity disappears
and slippage increases dramatically, creating arbitrage opportunities.
"""

import asyncio
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Optional, List, Tuple

from web3 import Web3
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import UNISWAP_V3_POOL_ABI


@dataclass
class ConcentratedLiquidityOpportunity:
    """Opportunity in concentrated liquidity pool."""
    pool_address: str
    token0: str
    token1: str
    fee: int
    
    # Current state
    current_tick: int
    sqrt_price_x96: int
    liquidity: int
    
    # Range boundaries
    tick_lower: int
    tick_upper: int
    
    # Distance to boundary (in ticks)
    ticks_to_lower: int
    ticks_to_upper: int
    
    # Opportunity metrics
    boundary_proximity_pct: float  # How close to boundary (0-100%)
    estimated_slippage: float  # Expected slippage multiplier
    potential_profit_bps: int  # Basis points
    
    # Position
    is_near_lower: bool  # Closer to lower boundary
    is_near_upper: bool  # Closer to upper boundary
    
    @property
    def is_opportunity(self) -> bool:
        """Check if this represents an arbitrage opportunity."""
        # Opportunity when within 5% of boundary
        return self.boundary_proximity_pct <= 5.0
    
    @property
    def urgency(self) -> str:
        """How urgent is this opportunity."""
        if self.boundary_proximity_pct <= 1.0:
            return "CRITICAL"
        elif self.boundary_proximity_pct <= 2.0:
            return "HIGH"
        elif self.boundary_proximity_pct <= 5.0:
            return "MEDIUM"
        return "LOW"


class ConcentratedLiquidityDetector:
    """
    Detect arbitrage opportunities in V3 concentrated liquidity pools.
    
    Strategy:
    1. Monitor V3 pools for price movements
    2. Calculate distance to liquidity range boundaries
    3. When price gets close to boundary, liquidity decreases
    4. Decreased liquidity = higher slippage = arbitrage opportunity
    5. Execute arbitrage before price crosses boundary
    
    Example:
    Pool: WETH/USDC with liquidity in range [1900, 2100]
    Current price: $2095
    Distance to upper: $5 (0.24%)
    
    Opportunity:
    - Liquidity providers are withdrawing
    - Slippage increasing
    - Arbitrage by swapping to push price back into range
    """
    
    # Tick spacing for different fee tiers
    TICK_SPACINGS = {
        100: 1,
        500: 10,
        3000: 60,
        10000: 200,
    }
    
    # Thresholds for opportunity detection
    PROXIMITY_THRESHOLD_PCT = 5.0  # Alert when within 5% of boundary
    CRITICAL_THRESHOLD_PCT = 1.0  # Critical when within 1%
    
    def __init__(
        self,
        w3: Web3,
        chain_id: int,
        min_profit_usd: Decimal = Decimal("10"),
    ):
        self.w3 = w3
        self.chain_id = chain_id
        self.min_profit_usd = min_profit_usd
        
        self._pool_contracts: dict[str, any] = {}
    
    async def scan_pool(
        self,
        pool_address: str,
        fee_tier: int,
    ) -> Optional[ConcentratedLiquidityOpportunity]:
        """
        Scan a single V3 pool for concentrated liquidity opportunities.
        
        Args:
            pool_address: Pool contract address
            fee_tier: Fee tier in parts per million (e.g., 3000 = 0.3%)
            
        Returns:
            Opportunity if found, None otherwise
        """
        try:
            pool = self._get_pool_contract(pool_address)
            
            # Get current state
            slot0 = await asyncio.to_thread(
                lambda: pool.functions.slot0().call()
            )
            
            sqrt_price_x96 = slot0[0]
            current_tick = slot0[1]
            
            # Get liquidity
            liquidity = await asyncio.to_thread(
                lambda: pool.functions.liquidity().call()
            )
            
            # Get token addresses
            token0 = await asyncio.to_thread(
                lambda: pool.functions.token0().call()
            )
            token1 = await asyncio.to_thread(
                lambda: pool.functions.token1().call()
            )
            
            # Find active tick range
            tick_spacing = self.TICK_SPACINGS.get(fee_tier, 60)
            
            # Calculate boundaries
            tick_lower = (current_tick // tick_spacing) * tick_spacing
            tick_upper = tick_lower + tick_spacing
            
            # Calculate distances
            ticks_to_lower = current_tick - tick_lower
            ticks_to_upper = tick_upper - current_tick
            
            # Determine which boundary is closer
            is_near_lower = ticks_to_lower < ticks_to_upper
            min_distance = min(ticks_to_lower, ticks_to_upper)
            
            # Calculate proximity percentage
            total_range = tick_upper - tick_lower
            proximity_pct = (min_distance / total_range) * 100
            
            # Only create opportunity if near boundary
            if proximity_pct > self.PROXIMITY_THRESHOLD_PCT:
                return None
            
            # Estimate slippage multiplier
            # When closer to boundary, slippage increases
            slippage_multiplier = 1.0 + (1.0 - proximity_pct / self.PROXIMITY_THRESHOLD_PCT)
            
            # Estimate profit potential
            # Higher slippage = more profit potential
            profit_bps = int(slippage_multiplier * 50)  # Base 50 bps
            
            return ConcentratedLiquidityOpportunity(
                pool_address=pool_address,
                token0=token0,
                token1=token1,
                fee=fee_tier,
                current_tick=current_tick,
                sqrt_price_x96=sqrt_price_x96,
                liquidity=liquidity,
                tick_lower=tick_lower,
                tick_upper=tick_upper,
                ticks_to_lower=ticks_to_lower,
                ticks_to_upper=ticks_to_upper,
                boundary_proximity_pct=proximity_pct,
                estimated_slippage=slippage_multiplier,
                potential_profit_bps=profit_bps,
                is_near_lower=is_near_lower,
                is_near_upper=not is_near_lower,
            )
            
        except Exception as e:
            logger.debug(f"Error scanning pool {pool_address}: {e}")
            return None
    
    async def scan_pools(
        self,
        pool_addresses: List[Tuple[str, int]],  # (address, fee_tier)
    ) -> List[ConcentratedLiquidityOpportunity]:
        """
        Scan multiple pools for opportunities.
        
        Args:
            pool_addresses: List of (address, fee_tier) tuples
            
        Returns:
            List of opportunities found
        """
        opportunities = []
        
        tasks = [
            self.scan_pool(addr, fee)
            for addr, fee in pool_addresses
        ]
        
        results = await asyncio.gather(*tasks)
        
        for opp in results:
            if opp and opp.is_opportunity:
                opportunities.append(opp)
        
        # Sort by proximity (closest first = most urgent)
        opportunities.sort(key=lambda o: o.boundary_proximity_pct)
        
        return opportunities
    
    def _get_pool_contract(self, pool_address: str):
        """Get or create pool contract instance."""
        pool_address = Web3.to_checksum_address(pool_address)
        
        if pool_address not in self._pool_contracts:
            self._pool_contracts[pool_address] = self.w3.eth.contract(
                address=pool_address,
                abi=UNISWAP_V3_POOL_ABI
            )
        
        return self._pool_contracts[pool_address]
    
    @staticmethod
    def tick_to_price(tick: int, decimals0: int = 18, decimals1: int = 18) -> Decimal:
        """Convert tick to price."""
        return Decimal("1.0001") ** tick * Decimal(10 ** (decimals0 - decimals1))
    
    @staticmethod
    def price_to_tick(price: Decimal, decimals0: int = 18, decimals1: int = 18) -> int:
        """Convert price to tick."""
        adjusted_price = price / Decimal(10 ** (decimals0 - decimals1))
        return int(Decimal("1.0001").ln() * adjusted_price.ln())


def format_opportunity(opp: ConcentratedLiquidityOpportunity) -> str:
    """Format opportunity for display."""
    direction = "LOWER" if opp.is_near_lower else "UPPER"
    
    return (
        f"[{opp.urgency}] Pool {opp.pool_address[:10]}... "
        f"| Fee: {opp.fee/10000:.2f}% "
        f"| {opp.boundary_proximity_pct:.2f}% to {direction} boundary "
        f"| Slippage: {opp.estimated_slippage:.2f}x "
        f"| Profit: {opp.potential_profit_bps} bps"
    )
