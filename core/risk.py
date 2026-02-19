"""
Risk Management Module
Configurable risk limits, trade validation, and liquidity requirements.
"""

import asyncio
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, List

from loguru import logger


class RiskAction(Enum):
    """Risk check result action."""
    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"


@dataclass
class RiskCheckResult:
    """Result of a risk check."""
    action: RiskAction
    reason: str
    details: dict = field(default_factory=dict)


@dataclass
class TradeRecord:
    """Record of a trade for risk tracking."""
    timestamp: datetime
    pair: str
    buy_dex: str
    sell_dex: str
    amount_in_usd: float
    expected_profit_usd: float
    actual_profit_usd: Optional[float]
    success: bool
    tx_hash: Optional[str] = None
    gas_cost_usd: float = 0.0


@dataclass
class LiquidityCheck:
    """Liquidity check result."""
    pool_address: str
    liquidity_usd: Decimal
    meets_minimum: bool
    slippage_estimate: Decimal
    warning: Optional[str] = None


class RiskManager:
    """
    Risk management with comprehensive checks:
    - Minimum liquidity: $35,000 USD
    - Trade size limits
    - Daily loss limits
    - Profitability validation (gas costs included)
    - Slippage protection
    - Cooldown periods
    """
    
    # Minimum liquidity threshold
    MIN_LIQUIDITY_USD = Decimal("35000")
    
    # Slippage thresholds by liquidity tier
    SLIPPAGE_THRESHOLDS = {
        Decimal("35000"): Decimal("0.03"),    # 3% max slippage for $35k-100k
        Decimal("100000"): Decimal("0.02"),   # 2% max slippage for $100k-500k
        Decimal("500000"): Decimal("0.01"),   # 1% max slippage for $500k+
    }
    
    def __init__(
        self,
        db_path: str = "data/risk.db",
        min_liquidity_usd: float = 35000.0,
        min_trade_size_usd: float = 100.0,
        max_trade_size_usd: float = 10000.0,
        max_portfolio_pct: float = 0.05,  # 5% max per trade
        max_daily_loss_usd: float = 500.0,
        cooldown_seconds: int = 60,
        max_slippage: float = 0.03,  # 3%
        dry_run: bool = True,
    ):
        self.db_path = db_path
        self.min_liquidity_usd = Decimal(str(min_liquidity_usd))
        self.min_trade_size = Decimal(str(min_trade_size_usd))
        self.max_trade_size = Decimal(str(max_trade_size_usd))
        self.max_portfolio_pct = Decimal(str(max_portfolio_pct))
        self.max_daily_loss = Decimal(str(max_daily_loss_usd))
        self.cooldown_seconds = cooldown_seconds
        self.max_slippage = Decimal(str(max_slippage))
        self.dry_run = dry_run
        
        self._init_db()
        
        # In-memory tracking
        self._daily_pnl: Dict[str, Decimal] = {}  # date -> pnl
        self._last_trade_times: Dict[str, datetime] = {}  # pair_key -> timestamp
        self._trade_count: Dict[str, int] = {}  # date -> count
        
    def _init_db(self):
        """Initialize risk tracking database."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TIMESTAMP,
                pair TEXT,
                dex1 TEXT,
                dex2 TEXT,
                amount_usd REAL,
                profit_usd REAL,
                gas_cost_usd REAL,
                net_profit_usd REAL,
                status TEXT
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_summary (
                date TEXT PRIMARY KEY,
                total_trades INTEGER,
                wins INTEGER,
                losses INTEGER,
                total_pnl REAL,
                total_gas REAL,
                net_pnl REAL
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pool_liquidity (
                pool_address TEXT PRIMARY KEY,
                liquidity_usd REAL,
                last_checked TIMESTAMP,
                meets_minimum BOOLEAN
            )
        ''')
        
        conn.commit()
        conn.close()
    
    def check_liquidity(
        self,
        pool_address: str,
        liquidity_usd: Decimal,
    ) -> LiquidityCheck:
        """
        Check if pool meets minimum liquidity requirements.
        Estimate slippage based on liquidity tier.
        """
        meets_minimum = liquidity_usd >= self.min_liquidity_usd
        
        # Estimate slippage based on liquidity
        slippage_estimate = Decimal("0.05")  # Default 5%
        for threshold, slippage in sorted(self.SLIPPAGE_THRESHOLDS.items(), reverse=True):
            if liquidity_usd >= threshold:
                slippage_estimate = slippage
                break
        
        warning = None
        if not meets_minimum:
            warning = f"Pool liquidity ${liquidity_usd:,.2f} below minimum ${self.min_liquidity_usd:,.2f}"
        elif slippage_estimate > self.max_slippage:
            warning = f"Estimated slippage {slippage_estimate*100:.1f}% exceeds max {self.max_slippage*100:.1f}%"
        
        return LiquidityCheck(
            pool_address=pool_address,
            liquidity_usd=liquidity_usd,
            meets_minimum=meets_minimum,
            slippage_estimate=slippage_estimate,
            warning=warning,
        )
    
    def calculate_profitability(
        self,
        gross_profit_usd: Decimal,
        gas_price_gwei: Decimal,
        gas_estimate: int,
        token_price_usd: Decimal = Decimal("3000"),  # ETH/BNB price
        swap_fees_usd: Decimal = Decimal("0"),
    ) -> Dict[str, Decimal]:
        """
        Calculate true profitability including all costs:
        - Gas costs
        - DEX swap fees
        - Potential slippage
        
        Returns detailed breakdown.
        """
        # Calculate gas cost in USD
        gas_cost_eth = gas_price_gwei * Decimal(gas_estimate) / Decimal(1e9)
        gas_cost_usd = gas_cost_eth * token_price_usd
        
        # Total costs
        total_costs = gas_cost_usd + swap_fees_usd
        
        # Net profit
        net_profit = gross_profit_usd - total_costs
        
        return {
            "gross_profit": gross_profit_usd,
            "gas_cost": gas_cost_usd,
            "swap_fees": swap_fees_usd,
            "total_costs": total_costs,
            "net_profit": net_profit,
            "is_profitable": net_profit > Decimal("0"),
            "profit_margin": (net_profit / gross_profit_usd * 100) if gross_profit_usd > 0 else Decimal("-100"),
        }
    
    async def validate_trade(
        self,
        pair_key: str,
        amount_usd: Decimal,
        gross_profit_usd: Decimal,
        gas_price_gwei: Decimal,
        gas_estimate: int,
        pool1_liquidity: Decimal,
        pool2_liquidity: Decimal,
        portfolio_value_usd: Decimal = Decimal("10000"),
    ) -> RiskCheckResult:
        """
        Comprehensive trade validation:
        1. Liquidity check (>= $35,000)
        2. Profitability check (net profit after gas > 0)
        3. Trade size limits
        4. Cooldown period
        5. Daily loss limit
        6. Slippage protection
        """
        warnings = []
        errors = []
        
        # 1. Check pool liquidity
        liq_check1 = self.check_liquidity("pool1", pool1_liquidity)
        liq_check2 = self.check_liquidity("pool2", pool2_liquidity)
        
        if not liq_check1.meets_minimum:
            errors.append(f"Pool 1 liquidity ${pool1_liquidity:,.0f} below minimum ${self.min_liquidity_usd:,.0f}")
        elif liq_check1.warning:
            warnings.append(liq_check1.warning)
            
        if not liq_check2.meets_minimum:
            errors.append(f"Pool 2 liquidity ${pool2_liquidity:,.0f} below minimum ${self.min_liquidity_usd:,.0f}")
        elif liq_check2.warning:
            warnings.append(liq_check2.warning)
        
        # 2. Calculate profitability
        profitability = self.calculate_profitability(
            gross_profit_usd=gross_profit_usd,
            gas_price_gwei=gas_price_gwei,
            gas_estimate=gas_estimate,
        )
        
        if not profitability["is_profitable"]:
            errors.append(
                f"Trade not profitable after gas: "
                f"gross=${gross_profit_usd:.2f}, "
                f"gas=${profitability['gas_cost']:.2f}, "
                f"net=${profitability['net_profit']:.2f}"
            )
        elif profitability["profit_margin"] < Decimal("10"):
            warnings.append(
                f"Low profit margin: {profitability['profit_margin']:.1f}%"
            )
        
        # 3. Trade size limits
        if amount_usd < self.min_trade_size:
            errors.append(f"Trade size ${amount_usd:.2f} below minimum ${self.min_trade_size}")
        elif amount_usd > self.max_trade_size:
            errors.append(f"Trade size ${amount_usd:.2f} exceeds maximum ${self.max_trade_size}")
        
        # Check portfolio percentage
        max_by_portfolio = portfolio_value_usd * self.max_portfolio_pct
        if amount_usd > max_by_portfolio:
            errors.append(
                f"Trade size ${amount_usd:.2f} exceeds {self.max_portfolio_pct*100}% of portfolio"
            )
        
        # 4. Cooldown check
        if pair_key in self._last_trade_times:
            last_trade = self._last_trade_times[pair_key]
            seconds_since = (datetime.utcnow() - last_trade).total_seconds()
            if seconds_since < self.cooldown_seconds:
                errors.append(
                    f"Cooldown active: {self.cooldown_seconds - seconds_since:.0f}s remaining"
                )
        
        # 5. Daily loss limit
        today = datetime.utcnow().strftime("%Y-%m-%d")
        daily_pnl = self._daily_pnl.get(today, Decimal("0"))
        if daily_pnl < -self.max_daily_loss:
            errors.append(
                f"Daily loss limit reached: ${abs(daily_pnl):.2f} loss (max: ${self.max_daily_loss})"
            )
        
        # 6. Slippage protection
        max_slippage_estimate = max(liq_check1.slippage_estimate, liq_check2.slippage_estimate)
        if max_slippage_estimate > self.max_slippage:
            errors.append(
                f"Estimated slippage {max_slippage_estimate*100:.1f}% exceeds max {self.max_slippage*100:.1f}%"
            )
        
        # Determine action
        if errors:
            action = RiskAction.BLOCK
        elif warnings:
            action = RiskAction.WARN
        else:
            action = RiskAction.ALLOW
        
        return RiskCheckResult(
            action=action,
            reason="; ".join(errors + warnings),
            details={
                "errors": errors,
                "warnings": warnings,
                "profitability": profitability,
            }
        )
    
    def record_trade(
        self,
        pair: str,
        dex1: str,
        dex2: str,
        amount_usd: Decimal,
        profit_usd: Decimal,
        gas_cost_usd: Decimal,
        status: str = "success",
    ):
        """Record trade for risk tracking."""
        net_profit = profit_usd - gas_cost_usd
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO trades (timestamp, pair, dex1, dex2, amount_usd, profit_usd, gas_cost_usd, net_profit_usd, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            datetime.utcnow().isoformat(),
            pair,
            dex1,
            dex2,
            float(amount_usd),
            float(profit_usd),
            float(gas_cost_usd),
            float(net_profit),
            status,
        ))
        conn.commit()
        conn.close()
        
        # Update daily PnL
        today = datetime.utcnow().strftime("%Y-%m-%d")
        self._daily_pnl[today] = self._daily_pnl.get(today, Decimal("0")) + net_profit
        
        logger.info(
            f"Trade recorded: {pair} | "
            f"Amount: ${amount_usd:.2f} | "
            f"Profit: ${profit_usd:.2f} | "
            f"Gas: ${gas_cost_usd:.2f} | "
            f"Net: ${net_profit:.2f}"
        )
    
    def get_daily_summary(self, date: str = None) -> Dict:
        """Get daily trading summary."""
        if date is None:
            date = datetime.utcnow().strftime("%Y-%m-%d")
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT 
                COUNT(*) as total_trades,
                SUM(CASE WHEN net_profit_usd > 0 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN net_profit_usd < 0 THEN 1 ELSE 0 END) as losses,
                COALESCE(SUM(profit_usd), 0) as total_profit,
                COALESCE(SUM(gas_cost_usd), 0) as total_gas,
                COALESCE(SUM(net_profit_usd), 0) as net_pnl
            FROM trades
            WHERE date(timestamp) = ?
        ''', (date,))
        
        row = cursor.fetchone()
        conn.close()
        
        return {
            "date": date,
            "total_trades": row[0] or 0,
            "wins": row[1] or 0,
            "losses": row[2] or 0,
            "total_profit": Decimal(str(row[3] or 0)),
            "total_gas": Decimal(str(row[4] or 0)),
            "net_pnl": Decimal(str(row[5] or 0)),
            "win_rate": (row[1] / row[0] * 100) if row[0] else 0,
        }
    
    def should_halt_trading(self) -> tuple[bool, str]:
        """Check if trading should be halted due to risk limits."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        daily_pnl = self._daily_pnl.get(today, Decimal("0"))
        
        if daily_pnl < -self.max_daily_loss:
            return True, f"Daily loss limit exceeded: ${abs(daily_pnl):.2f} loss"
        
        return False, ""
    
    def is_dry_run(self) -> bool:
        """Check if running in dry-run mode."""
        return self.dry_run
    
    def get_min_liquidity(self) -> Decimal:
        """Get minimum liquidity requirement."""
        return self.min_liquidity_usd
