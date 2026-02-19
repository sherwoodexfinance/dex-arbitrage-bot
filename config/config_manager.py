"""
Configuration Manager Module
Handles loading, validation, and management of bot configuration.
"""

import os
import re
from pathlib import Path
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings
import yaml
from dotenv import load_dotenv


load_dotenv()


class ChainConfig(BaseModel):
    """Configuration for a blockchain network."""
    enabled: bool = True
    name: str
    chain_id: int
    rpc_url: str
    rpc_url_backup: Optional[str] = None
    native_token: str = "ETH"
    gas_multiplier: float = 1.1
    max_gas_price_gwei: float = 50.0
    dexes: dict[str, dict[str, Any]] = Field(default_factory=dict)


class TokenPairConfig(BaseModel):
    """Configuration for a token pair to monitor."""
    token0: str
    token1: str
    symbol0: str
    symbol1: str
    chain: str
    min_liquidity_usd: float = 50000.0

    @field_validator('token0', 'token1')
    @classmethod
    def validate_address(cls, v: str) -> str:
        if not re.match(r'^0x[a-fA-F0-9]{40}$', v):
            raise ValueError(f'Invalid Ethereum address: {v}')
        return v.lower()


class TradingConfig(BaseModel):
    """Trading parameters configuration."""
    min_profit_usd: float = 5.0
    min_trade_size_usd: float = 100.0
    max_trade_size_usd: float = 10000.0
    max_wallet_usage_pct: float = 50.0
    slippage_tolerance: float = 0.005
    max_trades_per_pair_hour: int = 5
    trade_cooldown_seconds: int = 60


class RiskConfig(BaseModel):
    """Risk management configuration."""
    max_daily_loss_usd: float = 500.0
    max_loss_per_trade_pct: float = 2.0
    max_gas_price_gwei: float = 50.0
    max_consecutive_failures: int = 5
    dry_run: bool = True
    simulation_duration_minutes: int = 60


class ScannerConfig(BaseModel):
    """Scanner settings configuration."""
    poll_interval: float = 3.0
    max_concurrent_fetches: int = 10
    pool_cache_ttl: int = 3600
    min_pool_liquidity_usd: float = 50000.0


class DatabaseConfig(BaseModel):
    """Database configuration."""
    path: str = "./data/arbitrage.db"
    history_retention_days: int = 90


class LoggingConfig(BaseModel):
    """Logging configuration."""
    level: str = "INFO"
    file: str = "./data/arbitrage.log"
    max_file_size_mb: int = 50
    backup_count: int = 10

    @field_validator('level')
    @classmethod
    def validate_level(cls, v: str) -> str:
        valid_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if v.upper() not in valid_levels:
            raise ValueError(f'Invalid log level: {v}')
        return v.upper()


class AlertsConfig(BaseModel):
    """Alerts configuration."""
    telegram_enabled: bool = False
    alert_on_trade: bool = True
    alert_on_error: bool = True
    daily_summary_hour: int = 0


class BotConfig(BaseModel):
    """Main bot configuration."""
    chains: dict[str, ChainConfig] = Field(default_factory=dict)
    token_pairs: list[TokenPairConfig] = Field(default_factory=list)
    trading: TradingConfig = Field(default_factory=TradingConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    scanner: ScannerConfig = Field(default_factory=ScannerConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    alerts: AlertsConfig = Field(default_factory=AlertsConfig)


class EnvSettings(BaseSettings):
    """Environment variable settings."""
    base_rpc_url: Optional[str] = Field(None, alias='BASE_RPC_URL')
    base_rpc_url_backup: Optional[str] = Field(None, alias='BASE_RPC_URL_BACKUP')
    bnb_rpc_url: Optional[str] = Field(None, alias='BNB_RPC_URL')
    bnb_rpc_url_backup: Optional[str] = Field(None, alias='BNB_RPC_URL_BACKUP')
    private_key: Optional[str] = Field(None, alias='PRIVATE_KEY')
    keystore_path: Optional[str] = Field(None, alias='KEYSTORE_PATH')
    telegram_bot_token: Optional[str] = Field(None, alias='TELEGRAM_BOT_TOKEN')
    telegram_chat_id: Optional[str] = Field(None, alias='TELEGRAM_CHAT_ID')
    mainnet_warning: bool = Field(True, alias='MAINNET_WARNING')
    max_rps: int = Field(10, alias='MAX_RPS')
    request_timeout: int = Field(30, alias='REQUEST_TIMEOUT')


def substitute_env_vars(value: Any) -> Any:
    """Recursively substitute environment variables in configuration values."""
    if isinstance(value, str):
        pattern = r'\$\{([^}]+)\}'
        matches = re.findall(pattern, value)
        for match in matches:
            env_value = os.getenv(match, '')
            value = value.replace(f'${{{match}}}', env_value)
        return value
    elif isinstance(value, dict):
        return {k: substitute_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [substitute_env_vars(item) for item in value]
    return value


class ConfigManager:
    """Manages bot configuration loading and validation."""
    
    def __init__(self, config_path: str = "config/config.yaml"):
        self.config_path = Path(config_path)
        self.env_settings = EnvSettings()
        self._config: Optional[BotConfig] = None
    
    def load(self) -> BotConfig:
        """Load configuration from YAML file with environment variable substitution."""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")
        
        with open(self.config_path, 'r') as f:
            raw_config = yaml.safe_load(f)
        
        config = substitute_env_vars(raw_config)
        self._apply_env_overrides(config)
        self._config = BotConfig(**config)
        
        return self._config
    
    def _apply_env_overrides(self, config: dict) -> None:
        """Apply environment variable overrides to configuration."""
        if 'chains' not in config:
            config['chains'] = {}
        
        if 'base' in config['chains']:
            if self.env_settings.base_rpc_url:
                config['chains']['base']['rpc_url'] = self.env_settings.base_rpc_url
            if self.env_settings.base_rpc_url_backup:
                config['chains']['base']['rpc_url_backup'] = self.env_settings.base_rpc_url_backup
        
        if 'bnb' in config['chains']:
            if self.env_settings.bnb_rpc_url:
                config['chains']['bnb']['rpc_url'] = self.env_settings.bnb_rpc_url
            if self.env_settings.bnb_rpc_url_backup:
                config['chains']['bnb']['rpc_url_backup'] = self.env_settings.bnb_rpc_url_backup
        
        if 'alerts' not in config:
            config['alerts'] = {}
        if self.env_settings.telegram_bot_token:
            config['alerts']['telegram_enabled'] = True
            config['alerts']['telegram_bot_token'] = self.env_settings.telegram_bot_token
        if self.env_settings.telegram_chat_id:
            config['alerts']['telegram_chat_id'] = self.env_settings.telegram_chat_id
    
    @property
    def config(self) -> BotConfig:
        """Get loaded configuration."""
        if self._config is None:
            self._config = self.load()
        return self._config
    
    def get_enabled_chains(self) -> dict[str, ChainConfig]:
        """Get all enabled chain configurations."""
        return {
            name: chain for name, chain in self.config.chains.items() 
            if chain.enabled
        }
    
    def get_enabled_dexes(self, chain: str) -> dict[str, dict[str, Any]]:
        """Get all enabled DEX configurations for a chain."""
        if chain not in self.config.chains:
            return {}
        return {
            name: dex for name, dex in self.config.chains[chain].dexes.items()
            if dex.get('enabled', True)
        }
    
    def get_token_pairs_for_chain(self, chain: str) -> list[TokenPairConfig]:
        """Get all token pairs for a specific chain."""
        return [
            pair for pair in self.config.token_pairs 
            if pair.chain == chain
        ]
    
    def get_keystore_path(self) -> Optional[Path]:
        """Get keystore path from environment."""
        if self.env_settings.keystore_path:
            return Path(self.env_settings.keystore_path)
        return None
    
    def get_private_key_from_env(self) -> Optional[str]:
        """Get private key from environment (not recommended)."""
        return self.env_settings.private_key
    
    def should_warn_mainnet(self) -> bool:
        """Check if mainnet warning should be displayed."""
        return self.env_settings.mainnet_warning
    
    def get_max_rps(self) -> int:
        """Get maximum RPC requests per second."""
        return self.env_settings.max_rps
    
    def get_request_timeout(self) -> int:
        """Get request timeout in seconds."""
        return self.env_settings.request_timeout


config_manager = ConfigManager()
