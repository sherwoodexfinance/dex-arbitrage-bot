"""
Price Feed & Opportunity Scanner
Async concurrent price fetching and arbitrage opportunity detection.
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional
from enum import Enum
from pathlib import Path

from web3 import Web3
from loguru import logger

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import UNISWAP_V2_ROUTER_ABI, UNISWAP_V2_PAIR_ABI, UNISWAP_V3_POOL_ABI, UNISWAP_V3_QUOTER_ABI

from .pool_discovery import LiquidityPool as PoolInfo, DEXType


class OpportunityType(Enum):
    """Type of arbitrage opportunity."""
    SAME_CHAIN = "same_chain"
    CROSS_CHAIN = "cross_chain"


@dataclass
class PriceQuote:
    """Price quote from a DEX pool."""
    pool: PoolInfo
    amount_in: int
    amount_out: int
    effective_price: Decimal
    gas_estimate: Optional[int] = None
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


@dataclass
class ArbitrageOpportunity:
    """Detected arbitrage opportunity."""
    buy_pool: PoolInfo
    sell_pool: PoolInfo
    token_in: str
    token_out: str
    amount_in: int
    expected_amount_out_buy: int
    expected_amount_out_sell: int
    profit_raw: int
    profit_usd: Decimal
    gas_cost_estimate: Decimal
    net_profit_usd: Decimal
    price_diff_pct: Decimal
    opportunity_type: OpportunityType
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
    
    @property
    def pair_symbol(self) -> str:
        return f"{self.buy_pool.token0_symbol}/{self.buy_pool.token1_symbol}"
    
    @property
    def buy_dex(self) -> str:
        return self.buy_pool.dex
    
    @property
    def sell_dex(self) -> str:
        return self.sell_pool.dex
    
    @property
    def chain(self) -> str:
        return self.buy_pool.chain


class PriceScanner:
    """Scans pools for price discrepancies and arbitrage opportunities."""
    
    def __init__(
        self,
        w3: Web3,
        chain_name: str,
        chain_id: int,
        native_token: str = "ETH",
        native_token_price_usd: float = 3500.0,
    ):
        self.w3 = w3
        self.chain_name = chain_name
        self.chain_id = chain_id
        self.native_token = native_token
        self.native_token_price_usd = native_token_price_usd
        self._quoter_contracts: dict[str, any] = {}
    
    async def scan_pools(
        self,
        pools: list[PoolInfo],
        trade_amount_usd: float = 1000.0,
        min_profit_usd: float = 5.0,
        max_concurrent: int = 10,
    ) -> list[ArbitrageOpportunity]:
        """Scan all pools for arbitrage opportunities."""
        semaphore = asyncio.Semaphore(max_concurrent)
        
        pairs_pools = self._group_pools_by_pair(pools)
        
        opportunities = []
        
        async def scan_pair(pair_key: str, pool_list: list[PoolInfo]):
            async with semaphore:
                try:
                    pair_opps = await self._find_opportunities_for_pair(
                        pool_list,
                        trade_amount_usd,
                        min_profit_usd,
                    )
                    opportunities.extend(pair_opps)
                except Exception as e:
                    logger.debug(f"Error scanning pair {pair_key}: {e}")
        
        tasks = [
            scan_pair(pair_key, pool_list)
            for pair_key, pool_list in pairs_pools.items()
        ]
        
        await asyncio.gather(*tasks)
        
        opportunities.sort(key=lambda x: x.net_profit_usd, reverse=True)
        
        return opportunities
    
    def _group_pools_by_pair(
        self,
        pools: list[PoolInfo]
    ) -> dict[str, list[PoolInfo]]:
        """Group pools by token pair."""
        groups = {}
        
        for pool in pools:
            pair_key = f"{pool.token0}:{pool.token1}:{pool.chain}"
            
            if pair_key not in groups:
                groups[pair_key] = []
            
            groups[pair_key].append(pool)
        
        return groups
    
    async def _find_opportunities_for_pair(
        self,
        pools: list[PoolInfo],
        trade_amount_usd: float,
        min_profit_usd: float,
    ) -> list[ArbitrageOpportunity]:
        """Find arbitrage opportunities for a token pair."""
        if len(pools) < 2:
            return []
        
        opportunities = []
        
        token0 = pools[0].token0
        token1 = pools[0].token1
        decimals0 = pools[0].token0_decimals
        decimals1 = pools[0].token1_decimals
        symbol0 = pools[0].token0_symbol
        symbol1 = pools[0].token1_symbol
        
        stable_tokens = {'USDC', 'USDT', 'USDbC', 'DAI', 'BUSD'}
        is_stable0 = symbol0 in stable_tokens
        is_stable1 = symbol1 in stable_tokens
        
        if is_stable0:
            amount_in = int(trade_amount_usd * (10 ** decimals0))
            token_in = token0
            token_out = token1
        elif is_stable1:
            amount_in = int(trade_amount_usd * (10 ** decimals0))
            token_in = token0
            token_out = token1
        else:
            amount_in = int(trade_amount_usd / 10 * (10 ** decimals0))
            token_in = token0
            token_out = token1
        
        quotes = await self._get_all_quotes(pools, token_in, token_out, amount_in)
        
        if len(quotes) < 2:
            return []
        
        for i, quote1 in enumerate(quotes):
            for quote2 in quotes[i+1:]:
                opp = self._check_opportunity(
                    quote1, quote2,
                    token_in, token_out,
                    amount_in,
                    min_profit_usd,
                )
                if opp:
                    opportunities.append(opp)
                
                opp = self._check_opportunity(
                    quote2, quote1,
                    token_in, token_out,
                    amount_in,
                    min_profit_usd,
                )
                if opp:
                    opportunities.append(opp)
        
        return opportunities
    
    async def _get_all_quotes(
        self,
        pools: list[PoolInfo],
        token_in: str,
        token_out: str,
        amount_in: int,
    ) -> list[PriceQuote]:
        """Get price quotes from all pools."""
        quotes = []
        
        for pool in pools:
            try:
                quote = await self._get_quote(pool, token_in, token_out, amount_in)
                if quote:
                    quotes.append(quote)
            except Exception as e:
                logger.debug(f"Failed to get quote from {pool.dex}: {e}")
        
        return quotes
    
    async def _get_quote(
        self,
        pool: PoolInfo,
        token_in: str,
        token_out: str,
        amount_in: int,
    ) -> Optional[PriceQuote]:
        """Get price quote from a single pool."""
        if pool.dex_type == DEXType.UNISWAP_V2:
            return await self._get_v2_quote(pool, token_in, token_out, amount_in)
        else:
            return await self._get_v3_quote(pool, token_in, token_out, amount_in)
    
    async def _get_v2_quote(
        self,
        pool: PoolInfo,
        token_in: str,
        token_out: str,
        amount_in: int,
    ) -> Optional[PriceQuote]:
        """Get quote from V2-style pool using router."""
        from ..config import config_manager
        
        dex_config = config_manager.get_enabled_dexes(pool.chain).get(pool.dex)
        if not dex_config or 'router' not in dex_config:
            return None
        
        router_address = Web3.to_checksum_address(dex_config['router'])
        router = self.w3.eth.contract(
            address=router_address,
            abi=UNISWAP_V2_ROUTER_ABI
        )
        
        path = [
            Web3.to_checksum_address(token_in),
            Web3.to_checksum_address(token_out)
        ]
        
        try:
            amounts = await asyncio.to_thread(
                router.functions.getAmountsOut(amount_in, path).call
            )
            amount_out = amounts[-1]
        except Exception as e:
            logger.debug(f"V2 quote failed: {e}")
            return None
        
        decimals_in = pool.token0_decimals if token_in.lower() == pool.token0.lower() else pool.token1_decimals
        decimals_out = pool.token1_decimals if token_out.lower() == pool.token1.lower() else pool.token0_decimals
        
        effective_price = Decimal(str(amount_out)) * Decimal(10 ** decimals_in) / (Decimal(str(amount_in)) * Decimal(10 ** decimals_out))
        
        return PriceQuote(
            pool=pool,
            amount_in=amount_in,
            amount_out=amount_out,
            effective_price=effective_price,
        )
    
    async def _get_v3_quote(
        self,
        pool: PoolInfo,
        token_in: str,
        token_out: str,
        amount_in: int,
    ) -> Optional[PriceQuote]:
        """Get quote from V3-style pool using quoter."""
        from ..config import config_manager
        
        dex_config = config_manager.get_enabled_dexes(pool.chain).get(pool.dex)
        if not dex_config or 'quoter' not in dex_config:
            return None
        
        quoter_address = Web3.to_checksum_address(dex_config['quoter'])
        
        if quoter_address not in self._quoter_contracts:
            self._quoter_contracts[quoter_address] = self.w3.eth.contract(
                address=quoter_address,
                abi=UNISWAP_V3_QUOTER_ABI
            )
        
        quoter = self._quoter_contracts[quoter_address]
        
        fee = int(pool.fee * 1_000_000)
        
        params = {
            'tokenIn': Web3.to_checksum_address(token_in),
            'tokenOut': Web3.to_checksum_address(token_out),
            'amountIn': amount_in,
            'fee': fee,
            'sqrtPriceLimitX96': 0,
        }
        
        try:
            result = await asyncio.to_thread(
                quoter.functions.quoteExactInputSingle(params).call
            )
            amount_out = result[0]
            gas_estimate = result[3]
        except Exception as e:
            logger.debug(f"V3 quote failed: {e}")
            return None
        
        decimals_in = pool.token0_decimals if token_in.lower() == pool.token0.lower() else pool.token1_decimals
        decimals_out = pool.token1_decimals if token_out.lower() == pool.token1.lower() else pool.token0_decimals
        
        effective_price = Decimal(str(amount_out)) * Decimal(10 ** decimals_in) / (Decimal(str(amount_in)) * Decimal(10 ** decimals_out))
        
        return PriceQuote(
            pool=pool,
            amount_in=amount_in,
            amount_out=amount_out,
            effective_price=effective_price,
            gas_estimate=gas_estimate,
        )
    
    def _check_opportunity(
        self,
        buy_quote: PriceQuote,
        sell_quote: PriceQuote,
        token_in: str,
        token_out: str,
        amount_in: int,
        min_profit_usd: float,
    ) -> Optional[ArbitrageOpportunity]:
        """Check if there's an arbitrage opportunity between two quotes."""
        if buy_quote.amount_out >= sell_quote.amount_out:
            return None
        
        intermediate_amount = buy_quote.amount_out
        
        profit_raw = sell_quote.amount_out - amount_in
        
        decimals_out = buy_quote.pool.token1_decimals if token_out.lower() == buy_quote.pool.token1.lower() else buy_quote.pool.token0_decimals
        profit_usd = Decimal(str(profit_raw)) / Decimal(str(10 ** decimals_out))
        
        stable_tokens = {'USDC', 'USDT', 'USDbC', 'DAI', 'BUSD'}
        symbol_out = buy_quote.pool.token1_symbol if token_out.lower() == buy_quote.pool.token1.lower() else buy_quote.pool.token0_symbol
        
        if symbol_out not in stable_tokens:
            if symbol_out in {'WETH', 'ETH'}:
                profit_usd *= Decimal(str(self.native_token_price_usd))
            elif symbol_out in {'WBNB', 'BNB'}:
                profit_usd *= Decimal('600')
        
        gas_units = 200000
        gas_price = self.w3.eth.gas_price
        gas_cost_wei = gas_units * gas_price
        gas_cost_eth = Decimal(str(self.w3.from_wei(gas_cost_wei, 'ether')))
        gas_cost_usd = gas_cost_eth * Decimal(str(self.native_token_price_usd))
        
        net_profit_usd = profit_usd - gas_cost_usd
        
        if net_profit_usd < Decimal(str(min_profit_usd)):
            return None
        
        price_diff = abs(buy_quote.effective_price - sell_quote.effective_price)
        price_diff_pct = (price_diff / buy_quote.effective_price) * 100
        
        return ArbitrageOpportunity(
            buy_pool=buy_quote.pool,
            sell_pool=sell_quote.pool,
            token_in=token_in,
            token_out=token_out,
            amount_in=amount_in,
            expected_amount_out_buy=buy_quote.amount_out,
            expected_amount_out_sell=sell_quote.amount_out,
            profit_raw=profit_raw,
            profit_usd=profit_usd,
            gas_cost_estimate=gas_cost_usd,
            net_profit_usd=net_profit_usd,
            price_diff_pct=price_diff_pct,
            opportunity_type=OpportunityType.SAME_CHAIN,
        )
    
    async def get_gas_price(self) -> int:
        """Get current gas price."""
        return await asyncio.to_thread(lambda: self.w3.eth.gas_price)
    
    async def get_block_number(self) -> int:
        """Get current block number."""
        return await asyncio.to_thread(lambda: self.w3.eth.block_number)
