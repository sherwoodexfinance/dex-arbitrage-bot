# 🤖 Cross-DEX Arbitrage Bot

**Production-ready arbitrage bot for BASE and BNB Chain blockchains**

Monitor liquidity pools across multiple DEXes, identify profitable arbitrage opportunities, and execute trades automatically with comprehensive risk management.

---

## ⚠️ DISCLAIMER

**THIS SOFTWARE IS FOR EDUCATIONAL PURPOSES ONLY.**

- **Use at your own risk** - Trading cryptocurrencies involves significant financial risk
- **No guarantees** - Past performance does not guarantee future results
- **Test thoroughly** - Always test in dry-run mode before using real funds
- **Start small** - Begin with small amounts to understand the bot's behavior
- **Monitor actively** - Don't leave the bot unattended with significant funds
- **Understand the code** - Make sure you understand what the bot does before running it

The developers and contributors are NOT responsible for any financial losses incurred while using this software.

---

## 📋 Features

### Multi-Chain Support
- **BASE** - Coinbase's L2 blockchain
- **BNB Chain** - Binance Smart Chain

### Multi-DEX Support
- **Uniswap V2** compatible DEXes
- **Uniswap V3** pools with fee tiers (0.05%, 0.3%, 1%)
- **SushiSwap**
- **PancakeSwap** (BNB Chain)
- **BaseSwap** (BASE)
- **Aerodrome** (BASE)
- Easily add more DEXes via configuration

### Price Monitoring
- Real-time price fetching from multiple DEXes
- Concurrent async scanning for speed
- Automatic pool discovery from factory contracts
- Cached pool data for efficiency

### Arbitrage Detection
- Cross-DEX price difference detection
- Gas cost estimation
- Net profit calculation
- Opportunity ranking by profitability

### Risk Management
- **Configurable trade size limits** (min/max USD)
- **Wallet usage limits** (% of portfolio per trade)
- **Daily loss limits** - auto-halts bot when exceeded
- **Gas price protection** - won't trade when gas is too high
- **Cooldown periods** - prevents rapid-fire trades on same pair
- **Rate limiting** - max trades per pair per hour
- **Consecutive failure protection** - halts after N failed trades
- **Slippage protection** - configurable tolerance

### Execution Engine
- Automatic token approvals
- V2 and V3 swap execution
- Gas price optimization
- Transaction monitoring and retry logic
- Dry-run mode for testing

### User Interface
- Beautiful CLI with Rich library
- Live dashboard with real-time stats
- Interactive setup wizard
- Trade history viewer
- Configuration status display

### Notifications
- Telegram alerts for trades and errors
- Daily summaries
- Configurable alert levels

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11 or higher
- A wallet with ETH (for BASE) or BNB (for BNB Chain)
- RPC endpoints (can use free public ones or premium providers)

### Installation

```bash
# Clone or download the bot
cd arbitrage_bot

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
.\venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt
```

### Configuration

```bash
# Run the interactive setup wizard
python -m arbitrage_bot setup

# Or manually create .env file
cp .env.example .env
# Edit .env with your settings
```

### First Run (Dry-Run Mode)

```bash
# Test your configuration
python -m arbitrage_bot test

# Start in dry-run mode (no real trades)
python -m arbitrage_bot start --dry-run
```

### Going Live

```bash
# ⚠️ ONLY AFTER THOROUGH TESTING
python -m arbitrage_bot start --live
```

---

## 📖 CLI Commands

### `arb setup`
Interactive setup wizard for first-time configuration.
- Guides you through wallet setup
- Configures RPC endpoints
- Sets risk parameters
- Optional Telegram alerts

### `arb start`
Start the arbitrage bot.
```bash
python -m arbitrage_bot start [OPTIONS]

Options:
  --dry-run     Run in simulation mode (default)
  --live        Execute real trades ⚠️
  --config PATH Custom config file path
  --verbose     Enable detailed logging
```

### `arb test`
Test configuration and connections.
- Verifies RPC connectivity
- Checks wallet access
- Tests DEX contracts
- Validates configuration

### `arb status`
Display current configuration.
- Enabled chains
- DEX settings
- Risk parameters
- Mode (dry-run/live)

### `arb history`
View trade history.
```bash
python -m arbitrage_bot history [OPTIONS]

Options:
  --days N       Show last N days (default: 7)
  --pair SYMBOL  Filter by trading pair
  --success      Show only successful trades
```

### `arb pools`
Show discovered liquidity pools.
```bash
python -m arbitrage_bot pools [OPTIONS]

Options:
  --chain NAME   Chain name (base/bnb)
  --refresh      Force pool rediscovery
```

### `arb reset`
Reset bot state.
- Clears trade history
- Deletes cached pool data
- Removes all persistent state

---

## ⚙️ Configuration

### Environment Variables (.env)

```bash
# Wallet (choose one method)
PRIVATE_KEY=your_private_key_here
# OR
KEYSTORE_PATH=/path/to/keystore.json
KEYSTORE_PASSWORD=your_password

# RPC Endpoints
BASE_RPC_URL=https://mainnet.base.org
BNB_RPC_URL=https://bsc-dataseed.binance.org

# Risk Management
MIN_TRADE_SIZE_USD=100
MAX_TRADE_SIZE_USD=5000
MAX_DAILY_LOSS_USD=500
MAX_GAS_PRICE_GWEI=50

# Mode
DRY_RUN=true

# Telegram (optional)
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

### Configuration File (config/config.yaml)

The YAML file contains detailed settings for:
- Chain configurations (chain ID, native token, DEXes)
- DEX addresses (factory, router, quoter)
- Token pairs to monitor
- Scanner settings (poll interval, batch size)
- Execution settings (gas multiplier, slippage)
- Risk management parameters
- Logging and alerting options

See `config/config.yaml` for full documentation.

---

## 🏗️ Architecture

```
arbitrage_bot/
├── __init__.py           # Package initialization
├── __main__.py           # Entry point
├── requirements.txt      # Dependencies
├── .env.example          # Environment template
│
├── config/               # Configuration module
│   ├── __init__.py
│   ├── config.yaml       # Main configuration
│   └── config_manager.py # Config loading/validation
│
├── core/                 # Core business logic
│   ├── __init__.py
│   ├── bot.py           # Main orchestrator
│   ├── wallet.py        # Wallet/key management
│   ├── pool_discovery.py # Pool caching/discovery
│   ├── scanner.py       # Price monitoring
│   ├── risk.py          # Risk management
│   ├── executor.py      # Trade execution
│   └── logger.py        # Logging/alerting
│
├── cli/                  # Command-line interface
│   ├── __init__.py
│   └── main.py          # CLI commands
│
├── abis/                 # Contract ABIs
│   ├── erc20.json
│   ├── uniswap_v2_*.json
│   ├── uniswap_v3_*.json
│   └── multicall.json
│
└── data/                 # Persistent data
    ├── risk.db          # Trade history
    └── pools_*.db       # Pool cache
```

### How It Works

1. **Initialization**
   - Load configuration from .env and config.yaml
   - Initialize wallet with private key or keystore
   - Connect to RPC endpoints for each enabled chain
   - Setup risk manager with safety parameters

2. **Pool Discovery**
   - Query DEX factory contracts for pair addresses
   - Cache pool metadata (tokens, reserves, fee tiers)
   - Periodically refresh cache

3. **Price Scanning** (continuous loop)
   - For each enabled chain:
     - For each monitored token pair:
       - Fetch prices from all DEXes concurrently
       - Calculate price differences
       - Estimate gas costs
       - Calculate net profit

4. **Opportunity Detection**
   - Filter opportunities by minimum profit threshold
   - Rank by profitability
   - Emit opportunity events

5. **Risk Check** (before each trade)
   - Validate trade size limits
   - Check wallet balance usage
   - Verify gas price is acceptable
   - Ensure cooldown period has passed
   - Check rate limits
   - Verify daily loss limit not exceeded
   - Check for consecutive failures

6. **Trade Execution**
   - Approve tokens for router
   - Build swap transaction(s)
   - Estimate gas
   - Sign and send transaction
   - Monitor for confirmation
   - Record result in trade history

7. **Monitoring**
   - Update live dashboard
   - Send Telegram alerts
   - Log all activity

---

## 🛡️ Risk Management Details

### Trade Size Limits
- **Minimum**: Ignore opportunities below this size
- **Maximum**: Cap trade size to limit exposure

### Wallet Usage
- **Max %**: Don't risk more than X% of your portfolio per trade

### Daily Loss Limit
- **Max Loss USD**: Halt bot if daily losses exceed this amount
- Prevents catastrophic losses from market issues

### Gas Price Protection
- **Max Gwei**: Don't trade when gas is too expensive
- Adjust based on chain conditions

### Cooldown Period
- **Seconds**: Wait between trades on same pair
- Prevents rapid-fire trading during volatile conditions

### Rate Limiting
- **Max trades per pair per hour**: Limit exposure to specific pairs
- Reduces risk from price manipulation

### Consecutive Failures
- **Max failures**: Halt after N failed trades
- Prevents continued losses from systematic issues

---

## 📊 Expected Performance

### Profitability Factors
- **Market conditions**: Higher volatility = more opportunities
- **Capital allocation**: Larger trades = higher absolute profits
- **Gas costs**: Lower gas = better margins
- **Competition**: More bots = fewer opportunities

### Realistic Expectations
- **Good conditions**: 0.5-2% daily returns on capital
- **Normal conditions**: 0.1-0.5% daily returns
- **Poor conditions**: May find no profitable opportunities

### Important Notes
- Returns are NOT guaranteed
- Competition reduces opportunities over time
- Gas costs can exceed profits during high network activity
- Market making opportunities shift constantly
- Bot requires active monitoring and adjustment

---

## 🔧 Advanced Configuration

### Adding New DEXes

Edit `config/config.yaml`:

```yaml
chains:
  base:
    dexes:
      my_new_dex:
        enabled: true
        type: "uniswap_v2"  # or "uniswap_v3"
        factory: "0x..."
        router: "0x..."
        # For V3:
        quoter: "0x..."
        fee_tiers: [500, 3000, 10000]
```

### Adding New Token Pairs

```yaml
token_pairs:
  - ["0x...", "0x...", "TOKENA", "TOKENB"]
  # [token0_address, token1_address, symbol0, symbol1]
```

### Custom RPC Endpoints

For better performance, use premium RPC providers:
- Alchemy: https://alchemy.com
- Infura: https://infura.io
- QuickNode: https://quicknode.com

---

## 🧪 Testing

### Dry-Run Mode
Always test in dry-run mode first:
- No real transactions
- Simulates profit calculations
- Tests all other components
- Safe way to validate configuration

### Test Network
Consider testing on testnets:
- BASE Sepolia
- BNB Chain Testnet

### Monitoring Logs
Check logs in `data/logs/` for detailed information.

---

## 🐛 Troubleshooting

### "No pools found"
- Check RPC endpoint is working
- Verify DEX addresses in config
- Run with `--refresh` to force rediscovery

### "Insufficient balance"
- Fund wallet with native token (ETH/BNB)
- Check gas costs vs available balance

### "Gas price too high"
- Lower `MAX_GAS_PRICE_GWEI` in config
- Wait for lower network activity

### "Trade blocked by risk manager"
- Check risk parameters
- Review daily stats: `arb history`
- May need to reset: `arb reset`

### "RPC errors"
- Try different RPC endpoint
- Check rate limits on free providers
- Consider premium RPC provider

---

## 📚 Learning Resources

### DeFi Concepts
- [Uniswap V2 Documentation](https://docs.uniswap.org/protocol/V2/introduction)
- [Uniswap V3 Documentation](https://docs.uniswap.org/protocol/V3/introduction)
- [Arbitrage Strategies](https://www.investopedia.com/terms/a/arbitrage.asp)

### Blockchain Development
- [web3.py Documentation](https://web3py.readthedocs.io/)
- [Ethereum Development](https://ethereum.org/en/developers/)
- [BASE Documentation](https://docs.base.org/)
- [BNB Chain Documentation](https://docs.bnbchain.org/)

---

## 🤝 Contributing

Contributions are welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

---

## 📜 License

MIT License - See LICENSE file for details.

---

## ⚡ Quick Command Reference

```bash
# Setup
python -m arbitrage_bot setup

# Test
python -m arbitrage_bot test

# Start (dry-run)
python -m arbitrage_bot start

# Start (live - be careful!)
python -m arbitrage_bot start --live

# View status
python -m arbitrage_bot status

# View history
python -m arbitrage_bot history

# View pools
python -m arbitrage_bot pools --chain base

# Reset
python -m arbitrage_bot reset
```

---

**Remember: This is for educational purposes. Trade responsibly!** 🙏
