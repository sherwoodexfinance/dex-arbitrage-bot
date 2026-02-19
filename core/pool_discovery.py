"""
Pool Discovery Engine
Discovers and caches liquidity pools from DEX factories with automatic token enumeration.
"""

import asyncio
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Set, Dict, List
from dataclasses import dataclass, field
from enum import Enum
from decimal import Decimal

from web3 import Web3
from loguru import logger

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import UNISWAP_V2_FACTORY_ABI, UNISWAP_V2_PAIR_ABI, UNISWAP_V3_FACTORY_ABI, UNISWAP_V3_POOL_ABI, ERC20_ABI


class DEXType(Enum):
    """DEX pool type."""
    UNISWAP_V2 = "v2"
    UNISWAP_V3 = "v3"


@dataclass
class TokenInfo:
    """Token information."""
    address: str
    symbol: str
    name: str
    decimals: int
    is_stable: bool = False
    is_native: bool = False
    price_usd: Decimal = Decimal("0")
    discovered_at: datetime = None


@dataclass
class LiquidityPool:
    """Detailed liquidity pool information."""
    address: str
    token0: TokenInfo
    token1: TokenInfo
    dex_name: str
    dex_type: DEXType
    reserve0: int
    reserve1: int
    liquidity_usd: Decimal
    fee_tier: Optional[int] = None  # For V3 pools
    is_verified: bool = False
    last_updated: datetime = None


class TokenDiscovery:
    """Automatic token discovery from multiple sources."""
    
    # Known stablecoins for filtering
    STABLECOINS = {
        # Ethereum
        "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48": "USDC",
        "0xdAC17F958D2ee523a2206206994597C13D831ec7": "USDT",
        "0x6B175474E89094C44Da98b954EescdCAE2D3aB71": "DAI",
        "0x8E870D67F660D95d5be530380D0eC0bd388289E1": "PAX",
        # BASE
        "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913": "USDC",
        "0xd9aAEc86B65D86f6A7B5B1b0c42FFA531710b6CA": "USDbC",
        # BNB Chain
        "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d": "USDC",
        "0x55d398326f99059fF775485246999027B3197955": "USDT",
        "0x1AF3F329e8be154074D8769D1FFa4eE058B1DBc3": "DAI",
    }
    
    # Native tokens
    NATIVE_TOKENS = {
        1: {"symbol": "ETH", "name": "Ethereum", "decimals": 18},
        8453: {"symbol": "ETH", "name": "Ethereum", "decimals": 18},
        56: {"symbol": "BNB", "name": "BNB", "decimals": 18},
    }
    
    # WETH/WBNB addresses
    WRAPPED_NATIVE = {
        1: "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",  # WETH
        8453: "0x4200000000000000000000000000000000000006",  # WETH on BASE
        56: "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c",  # WBNB
    }
    
    def __init__(self, w3: Web3, chain_id: int, db_path: str = "data/tokens.db"):
        self.w3 = w3
        self.chain_id = chain_id
        self.db_path = db_path
        self._init_db()
        self._known_tokens: Dict[str, TokenInfo] = {}
        
    def _init_db(self):
        """Initialize token database."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tokens (
                address TEXT PRIMARY KEY,
                symbol TEXT,
                name TEXT,
                decimals INTEGER,
                is_stable BOOLEAN,
                is_native BOOLEAN,
                price_usd REAL,
                discovered_at TIMESTAMP,
                last_updated TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pair_blacklist (
                pair_address TEXT PRIMARY KEY,
                reason TEXT,
                added_at TIMESTAMP
            )
        ''')
        conn.commit()
        conn.close()
    
    async def discover_tokens_from_factory(
        self,
        factory_address: str,
        from_block: int = 0,
        max_pairs: int = 5000,
    ) -> Set[str]:
        """Discover all tokens from a DEX factory by scanning PairCreated events."""
        discovered_tokens = set()
        
        try:
            factory = self.w3.eth.contract(
                address=Web3.to_checksum_address(factory_address),
                abi=UNISWAP_V2_FACTORY_ABI
            )
            
            # Get current block
            current_block = self.w3.eth.block_number
            
            # Scan in chunks of 10000 blocks
            chunk_size = 10000
            pairs_found = 0
            
            for start_block in range(max(from_block, current_block - 100000), current_block, chunk_size):
                if pairs_found >= max_pairs:
                    break
                    
                end_block = min(start_block + chunk_size, current_block)
                
                try:
                    # Get PairCreated events
                    events = await asyncio.to_thread(
                        lambda: factory.events.PairCreated().get_log_entries(
                            fromBlock=start_block,
                            toBlock=end_block
                        )
                    )
                    
                    for event in events:
                        token0 = Web3.to_checksum_address(event['args']['token0'])
                        token1 = Web3.to_checksum_address(event['args']['token1'])
                        discovered_tokens.add(token0)
                        discovered_tokens.add(token1)
                        pairs_found += 1
                        
                        if pairs_found >= max_pairs:
                            break
                            
                except Exception as e:
                    logger.debug(f"Error scanning blocks {start_block}-{end_block}: {e}")
                    continue
                    
        except Exception as e:
            logger.error(f"Error discovering tokens from factory {factory_address}: {e}")
            
        logger.info(f"Discovered {len(discovered_tokens)} unique tokens from factory")
        return discovered_tokens
    
    async def get_token_info(self, token_address: str) -> Optional[TokenInfo]:
        """Get token information from contract."""
        try:
            token = self.w3.eth.contract(
                address=Web3.to_checksum_address(token_address),
                abi=ERC20_ABI
            )
            
            # Try to get token info
            symbol, name, decimals = await asyncio.gather(
                asyncio.to_thread(lambda: token.functions.symbol().call()),
                asyncio.to_thread(lambda: token.functions.name().call()),
                asyncio.to_thread(lambda: token.functions.decimals().call()),
                return_exceptions=True
            )
            
            # Handle potential errors
            if isinstance(symbol, Exception):
                symbol = "UNKNOWN"
            if isinstance(name, Exception):
                name = "Unknown Token"
            if isinstance(decimals, Exception):
                decimals = 18
                
            is_stable = token_address.lower() in {a.lower() for a in self.STABLECOINS}
            
            return TokenInfo(
                address=Web3.to_checksum_address(token_address),
                symbol=str(symbol),
                name=str(name),
                decimals=int(decimals),
                is_stable=is_stable,
                discovered_at=datetime.utcnow()
            )
            
        except Exception as e:
            logger.debug(f"Error getting token info for {token_address}: {e}")
            return None
    
    async def scan_all_dex_pools(
        self,
        dex_configs: Dict[str, dict],
        min_liquidity_usd: Decimal = Decimal("35000"),
    ) -> List[LiquidityPool]:
        """Scan all DEXes for pools meeting minimum liquidity requirements."""
        all_pools = []
        
        for dex_name, dex_config in dex_configs.items():
            try:
                pools = await self._scan_dex_pools(
                    dex_name=dex_name,
                    dex_config=dex_config,
                    min_liquidity_usd=min_liquidity_usd,
                )
                all_pools.extend(pools)
                logger.info(f"Found {len(pools)} qualifying pools on {dex_name}")
            except Exception as e:
                logger.error(f"Error scanning {dex_name}: {e}")
                
        return all_pools
    
    async def _scan_dex_pools(
        self,
        dex_name: str,
        dex_config: dict,
        min_liquidity_usd: Decimal,
    ) -> List[LiquidityPool]:
        """Scan a single DEX for qualifying pools."""
        pools = []
        
        if dex_config.get('type') == 'v2':
            pools = await self._scan_v2_pools(
                dex_name=dex_name,
                dex_config=dex_config,
                min_liquidity_usd=min_liquidity_usd,
            )
        elif dex_config.get('type') == 'v3':
            pools = await self._scan_v3_pools(
                dex_name=dex_name,
                dex_config=dex_config,
                min_liquidity_usd=min_liquidity_usd,
            )
            
        return pools
    
    async def _scan_v2_pools(
        self,
        dex_name: str,
        dex_config: dict,
        min_liquidity_usd: Decimal,
    ) -> List[LiquidityPool]:
        """Scan V2 pools with liquidity filtering."""
        pools = []
        
        try:
            factory_address = dex_config.get('factory')
            if not factory_address:
                return pools
                
            factory = self.w3.eth.contract(
                address=Web3.to_checksum_address(factory_address),
                abi=UNISWAP_V2_FACTORY_ABI
            )
            
            # Get all pairs count
            try:
                all_pairs_length = await asyncio.to_thread(
                    lambda: factory.functions.allPairsLength().call()
                )
            except:
                all_pairs_length = 1000  # Default limit
                
            # Scan pairs in batches
            batch_size = 100
            for i in range(0, min(all_pairs_length, 5000), batch_size):
                batch_pools = await self._process_v2_pair_batch(
                    factory=factory,
                    start_idx=i,
                    end_idx=min(i + batch_size, all_pairs_length),
                    dex_name=dex_name,
                    min_liquidity_usd=min_liquidity_usd,
                )
                pools.extend(batch_pools)
                
        except Exception as e:
            logger.error(f"Error scanning V2 pools on {dex_name}: {e}")
            
        return pools
    
    async def _process_v2_pair_batch(
        self,
        factory,
        start_idx: int,
        end_idx: int,
        dex_name: str,
        min_liquidity_usd: Decimal,
    ) -> List[LiquidityPool]:
        """Process a batch of V2 pairs."""
        pools = []
        
        for i in range(start_idx, end_idx):
            try:
                pair_address = await asyncio.to_thread(
                    lambda idx=i: factory.functions.allPairs(idx).call()
                )
                
                pair_contract = self.w3.eth.contract(
                    address=Web3.to_checksum_address(pair_address),
                    abi=UNISWAP_V2_PAIR_ABI
                )
                
                # Get reserves and tokens
                reserves, token0, token1 = await asyncio.gather(
                    asyncio.to_thread(lambda: pair_contract.functions.getReserves().call()),
                    asyncio.to_thread(lambda: pair_contract.functions.token0().call()),
                    asyncio.to_thread(lambda: pair_contract.functions.token1().call()),
                )
                
                reserve0, reserve1 = reserves[0], reserves[1]
                
                # Get token info
                token0_info = await self.get_token_info(token0)
                token1_info = await self.get_token_info(token1)
                
                if not token0_info or not token1_info:
                    continue
                    
                # Calculate liquidity in USD
                liquidity_usd = await self._calculate_liquidity_usd(
                    token0_info=token0_info,
                    token1_info=token1_info,
                    reserve0=reserve0,
                    reserve1=reserve1,
                )
                
                # Filter by minimum liquidity
                if liquidity_usd < min_liquidity_usd:
                    continue
                    
                # Check for honeypot/red flags
                if await self._check_pool_safety(pair_address, token0, token1):
                    pools.append(LiquidityPool(
                        address=Web3.to_checksum_address(pair_address),
                        token0=token0_info,
                        token1=token1_info,
                        dex_name=dex_name,
                        dex_type=DEXType.V2,
                        reserve0=reserve0,
                        reserve1=reserve1,
                        liquidity_usd=liquidity_usd,
                        is_verified=True,
                        last_updated=datetime.utcnow(),
                    ))
                    
            except Exception as e:
                logger.debug(f"Error processing pair {i}: {e}")
                continue
                
        return pools
    
    async def _scan_v3_pools(
        self,
        dex_name: str,
        dex_config: dict,
        min_liquidity_usd: Decimal,
    ) -> List[LiquidityPool]:
        """Scan V3 pools with liquidity filtering."""
        pools = []
        
        try:
            factory_address = dex_config.get('factory')
            if not factory_address:
                return pools
                
            factory = self.w3.eth.contract(
                address=Web3.to_checksum_address(factory_address),
                abi=UNISWAP_V3_FACTORY_ABI
            )
            
            # Common fee tiers
            fee_tiers = [100, 500, 2500, 3000, 10000]
            
            # Get wrapped native token for this chain
            wnative = self.WRAPPED_NATIVE.get(self.chain_id)
            
            # Get known tokens to check
            tokens_to_check = set(self.STABLECOINS.keys())
            if wnative:
                tokens_to_check.add(wnative)
                
            # Load additional tokens from database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT address FROM tokens")
            for row in cursor.fetchall():
                tokens_to_check.add(row[0])
            conn.close()
            
            # Check all token combinations
            tokens_list = list(tokens_to_check)
            for i, token0 in enumerate(tokens_list):
                for token1 in tokens_list[i+1:]:
                    for fee in fee_tiers:
                        try:
                            pool_address = await asyncio.to_thread(
                                lambda t0=token0, t1=token1, f=fee: 
                                factory.functions.getPool(
                                    Web3.to_checksum_address(t0),
                                    Web3.to_checksum_address(t1),
                                    f
                                ).call()
                            )
                            
                            if pool_address == "0x0000000000000000000000000000000000000000":
                                continue
                                
                            pool_info = await self._get_v3_pool_info(
                                pool_address=pool_address,
                                dex_name=dex_name,
                                fee=fee,
                                min_liquidity_usd=min_liquidity_usd,
                            )
                            
                            if pool_info:
                                pools.append(pool_info)
                                
                        except Exception as e:
                            continue
                            
        except Exception as e:
            logger.error(f"Error scanning V3 pools on {dex_name}: {e}")
            
        return pools
    
    async def _get_v3_pool_info(
        self,
        pool_address: str,
        dex_name: str,
        fee: int,
        min_liquidity_usd: Decimal,
    ) -> Optional[LiquidityPool]:
        """Get V3 pool information."""
        try:
            pool = self.w3.eth.contract(
                address=Web3.to_checksum_address(pool_address),
                abi=UNISWAP_V3_POOL_ABI
            )
            
            token0, token1, liquidity, slot0 = await asyncio.gather(
                asyncio.to_thread(lambda: pool.functions.token0().call()),
                asyncio.to_thread(lambda: pool.functions.token1().call()),
                asyncio.to_thread(lambda: pool.functions.liquidity().call()),
                asyncio.to_thread(lambda: pool.functions.slot0().call()),
            )
            
            if liquidity == 0:
                return None
                
            token0_info = await self.get_token_info(token0)
            token1_info = await self.get_token_info(token1)
            
            if not token0_info or not token1_info:
                return None
                
            # Estimate liquidity (simplified)
            sqrt_price_x96 = slot0[0]
            # Rough USD estimation
            liquidity_usd = Decimal(liquidity) * Decimal(2) / Decimal(10**18)
            
            if liquidity_usd < min_liquidity_usd:
                return None
                
            return LiquidityPool(
                address=Web3.to_checksum_address(pool_address),
                token0=token0_info,
                token1=token1_info,
                dex_name=dex_name,
                dex_type=DEXType.V3,
                reserve0=0,  # V3 doesn't have reserves
                reserve1=0,
                liquidity_usd=liquidity_usd,
                fee_tier=fee,
                is_verified=True,
                last_updated=datetime.utcnow(),
            )
            
        except Exception as e:
            return None
    
    async def _calculate_liquidity_usd(
        self,
        token0_info: TokenInfo,
        token1_info: TokenInfo,
        reserve0: int,
        reserve1: int,
    ) -> Decimal:
        """Calculate total liquidity in USD."""
        try:
            # Get prices for tokens
            price0 = await self._get_token_price(token0_info)
            price1 = await self._get_token_price(token1_info)
            
            # Calculate USD value
            value0 = Decimal(reserve0) / Decimal(10**token0_info.decimals) * price0
            value1 = Decimal(reserve1) / Decimal(10**token1_info.decimals) * price1
            
            return value0 + value1
            
        except Exception:
            # Fallback: use stable coin as reference
            if token0_info.is_stable:
                return Decimal(reserve0) / Decimal(10**token0_info.decimals) * Decimal(2)
            elif token1_info.is_stable:
                return Decimal(reserve1) / Decimal(10**token1_info.decimals) * Decimal(2)
            else:
                return Decimal("0")
    
    async def _get_token_price(self, token: TokenInfo) -> Decimal:
        """Get token price in USD."""
        if token.is_stable:
            return Decimal("1")
            
        # TODO: Integrate with price oracles (Chainlink, etc.)
        # For now, return estimated price
        if token.symbol in ["ETH", "WETH"]:
            return Decimal("3000")  # Approximate ETH price
        elif token.symbol in ["BNB", "WBNB"]:
            return Decimal("600")  # Approximate BNB price
            
        return Decimal("0")
    
    async def _check_pool_safety(self, pair_address: str, token0: str, token1: str) -> bool:
        """Check for honeypot and other safety issues."""
        # Skip if either token is a known scam
        # This is a simplified check - expand with more sophisticated detection
        
        # Check for common honeypot indicators:
        # 1. No liquidity locked
        # 2. Transfer fees > 10%
        # 3. Max transaction limits
        # 4. Blacklist functions
        
        # For now, return True for basic filtering
        # TODO: Add comprehensive safety checks
        return True
    
    def get_wrapped_native(self) -> Optional[str]:
        """Get wrapped native token address for current chain."""
        return self.WRAPPED_NATIVE.get(self.chain_id)
    
    def get_stablecoins(self) -> Dict[str, str]:
        """Get stablecoin addresses for current chain."""
        return {addr: sym for addr, sym in self.STABLECOINS.items()}


class PoolDiscovery:
    """Enhanced pool discovery with automatic scanning."""
    
    def __init__(
        self,
        w3: Web3,
        chain_id: int,
        db_path: str = "data/pools.db",
        min_liquidity_usd: float = 35000.0,
    ):
        self.w3 = w3
        self.chain_id = chain_id
        self.db_path = db_path
        self.min_liquidity_usd = Decimal(str(min_liquidity_usd))
        self._init_db()
        self.token_discovery = TokenDiscovery(w3, chain_id, db_path)
        
    def _init_db(self):
        """Initialize database for pool storage."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pools (
                address TEXT PRIMARY KEY,
                token0_address TEXT,
                token1_address TEXT,
                dex_name TEXT,
                dex_type TEXT,
                liquidity_usd REAL,
                fee_tier INTEGER,
                is_verified BOOLEAN,
                last_updated TIMESTAMP,
                blacklisted BOOLEAN DEFAULT FALSE
            )
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_pools_liquidity ON pools(liquidity_usd)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_pools_tokens ON pools(token0_address, token1_address)
        ''')
        
        conn.commit()
        conn.close()
    
    async def discover_all_pools(
        self,
        dex_configs: Dict[str, dict],
        force_refresh: bool = False,
    ) -> List[LiquidityPool]:
        """Discover all pools across all DEXes with minimum liquidity filter."""
        
        # Check if we need to refresh
        if not force_refresh:
            cached = self._load_cached_pools()
            if cached:
                logger.info(f"Loaded {len(cached)} pools from cache")
                return cached
        
        # Scan all DEXes
        all_pools = await self.token_discovery.scan_all_dex_pools(
            dex_configs=dex_configs,
            min_liquidity_usd=self.min_liquidity_usd,
        )
        
        # Save to cache
        self._save_pools_to_cache(all_pools)
        
        logger.info(f"Discovered {len(all_pools)} qualifying pools (>= ${self.min_liquidity_usd} liquidity)")
        return all_pools
    
    def _load_cached_pools(self, max_age_hours: int = 24) -> List[LiquidityPool]:
        """Load pools from cache if not too old."""
        # Implementation for loading cached pools
        return []
    
    def _save_pools_to_cache(self, pools: List[LiquidityPool]):
        """Save discovered pools to cache."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        for pool in pools:
            cursor.execute('''
                INSERT OR REPLACE INTO pools 
                (address, token0_address, token1_address, dex_name, dex_type, liquidity_usd, fee_tier, is_verified, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                pool.address,
                pool.token0.address,
                pool.token1.address,
                pool.dex_name,
                pool.dex_type.value,
                float(pool.liquidity_usd),
                pool.fee_tier,
                pool.is_verified,
                pool.last_updated.isoformat() if pool.last_updated else None,
            ))
        
        conn.commit()
        conn.close()
    
    def blacklist_pool(self, pool_address: str, reason: str):
        """Blacklist a problematic pool."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE pools SET blacklisted = TRUE WHERE address = ?
        ''', (pool_address,))
        conn.commit()
        conn.close()
        logger.warning(f"Blacklisted pool {pool_address}: {reason}")
    
    def get_pools_for_pair(self, token0: str, token1: str) -> List[LiquidityPool]:
        """Get all pools for a token pair."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM pools 
            WHERE ((token0_address = ? AND token1_address = ?) 
                   OR (token0_address = ? AND token1_address = ?))
            AND blacklisted = FALSE
            AND liquidity_usd >= ?
            ORDER BY liquidity_usd DESC
        ''', (token0.lower(), token1.lower(), token1.lower(), token0.lower(), float(self.min_liquidity_usd)))
        
        # Convert rows to LiquidityPool objects
        # ... implementation
        conn.close()
        return []
