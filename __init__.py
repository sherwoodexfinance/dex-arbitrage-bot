"""
Arbitrage Bot - Cross-DEX Arbitrage for BASE and BNB Chain

A production-ready arbitrage bot that monitors liquidity pools across
multiple DEXes, identifies profitable opportunities, and executes trades
automatically with robust risk management.

Features:
- Multi-chain support (BASE, BNB Chain)
- Multi-DEX support (Uniswap V2/V3, SushiSwap, PancakeSwap, etc.)
- Real-time price monitoring
- Automatic trade execution
- Comprehensive risk management
- Beautiful CLI dashboard
- Telegram alerts

Usage:
    arb setup          # Interactive configuration wizard
    arb test           # Test connections
    arb start          # Start the bot
    arb status         # Show configuration
    arb history        # Show trade history
"""

__version__ = "1.0.0"
__author__ = "Arbitrage Bot Team"
__license__ = "MIT"

from .core import (
    setup_logging,
    Wallet,
    WalletManager,
    PoolDiscovery,
    PoolInfo,
    PriceScanner,
    ArbitrageOpportunity,
    RiskManager,
    TradeExecutor,
    TransactionStatus,
)

from .config import ConfigManager, BotConfig, config_manager

__all__ = [
    '__version__',
    'setup_logging',
    'Wallet',
    'WalletManager',
    'PoolDiscovery',
    'PoolInfo',
    'PriceScanner',
    'ArbitrageOpportunity',
    'RiskManager',
    'TradeExecutor',
    'TransactionStatus',
    'ConfigManager',
    'BotConfig',
    'config_manager',
]
