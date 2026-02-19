# 🤖 Cross-DEX Arbitrage Bot

**Production-ready arbitrage bot for BASE and BNB Chain blockchains**

[![GitHub](https://img.shields.io/badge/GitHub-sherwoodexfinance%2Fdex--arbitrage--bot-blue)](https://github.com/sherwoodexfinance/dex-arbitrage-bot)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## ⚡ Features

### Core Features
- 🔄 **Multi-DEX Support** - Uniswap V2/V3, PancakeSwap, SushiSwap, BaseSwap, Aerodrome, and more
- 🌊 **Automatic Pool Discovery** - Scans all pools from DEX factories
- 💰 **$35k Liquidity Filter** - Excludes shitcoins, prevents high slippage
- ⛽ **Gas-Aware Execution** - Calculates profitability after gas costs
- 🛡️ **Risk Management** - Daily limits, cooldowns, slippage protection
- 📊 **Telegram Alerts** - Real-time notifications

### Advanced Features (NEW!)
- 💸 **Flash Loans** - Zero-capital arbitrage with Aave V3 integration
- 🛡️ **MEV Protection** - Flashbots integration, private mempool
- 🔺 **Triangular Arbitrage** - 3-token paths for higher profits
- ⚡ **Gas Optimization** - EIP-1559 optimization, batch transactions
- 🔍 **Mempool Monitoring** - Detect opportunities before they're mined

## 📦 Installation

```bash
# Clone repository
git clone https://github.com/sherwoodexfinance/dex-arbitrage-bot.git
cd dex-arbitrage-bot

# Install dependencies
pip install -r requirements.txt

# Or install as package
pip install -e .
```

## 🚀 Quick Start

### 1. Setup Configuration

```bash
# Copy example env
cp .env.example .env

# Edit with your credentials
nano .env
```

Required environment variables:
```env
# BASE Chain
BASE_RPC_URL=https://mainnet.base.org
BASE_PRIVATE_KEY=your_private_key_here

# BNB Chain
BNB_RPC_URL=https://bsc-dataseed.binance.org
BNB_PRIVATE_KEY=your_private_key_here
```

### 2. Run Setup Wizard

```bash
arb setup
```

### 3. Test Connection

```bash
arb test --chain base
```

### 4. Discover Pools

```bash
arb discover --chain base
```

### 5. Find Opportunities

```bash
# Simple arbitrage
arb scan --chain base --min-profit 5

# Triangular arbitrage
arb triangular --chain base --min-profit 10
```

### 6. Run Bot

```bash
# Dry-run (recommended first!)
arb start --dry-run

# Live mode (use with caution!)
arb start --live
```

## 💸 Flash Loan Arbitrage

Execute arbitrage with zero capital using flash loans:

```bash
# View flash loan options
arb flash-loan --help

# Execute flash loan arbitrage
arb flash-loan \
  --asset 0x4200000000000000000000000000000000000006 \
  --amount 10 \
  --provider aave \
  --path 0x... 0x... 0x... \
  --router 0x... --router 0x... \
  --dry-run
```

### Supported Flash Loan Providers
- **Aave V3** - 0.09% fee (BASE, BNB Chain, Ethereum)
- **DyDx** - 0% fee (Ethereum only)
- **Balancer** - 0% fee

## 🛡️ MEV Protection

Protect your transactions from frontrunning:

```bash
# View MEV protection status
arb mev-protect

# Start mempool monitoring
arb mev-protect --monitor
```

Features:
- Flashbots private mempool
- Frontrun protection
- Sandwich attack prevention

## ⛽ Gas Optimization

View current gas prices and estimates:

```bash
# View gas prices
arb gas --chain base

# Estimate for specific operation
arb gas --op flash_loan --chain base
```

Supported operations:
- `simple_transfer` - 21,000 gas
- `erc20_transfer` - 65,000 gas
- `swap` - 150,000 gas
- `flash_loan` - 500,000 gas
- `triangular_arb` - 400,000 gas

## 🔺 Triangular Arbitrage

Find 3-token arbitrage paths:

```bash
# Scan for triangular opportunities
arb triangular --chain base --min-profit 5 --max-paths 20
```

Example path: `WETH -> USDC -> DAI -> WETH`

## 📊 Supported DEXes

### BASE Chain
| DEX | Type | Router |
|-----|------|--------|
| Uniswap V3 | V3 | `0x2626664c2603336E57B271c5C0b26F421741e481` |
| BaseSwap | V2 | `0x327Df1E6de05895d2ab08513aaDD9313Fe505d86` |
| Aerodrome | V2 | `0xcF77a3Ba9A5CA399B7c97c74d54e5b1Beb874E43` |
| SushiSwap | V2/V3 | `0x6BDED42c6DA8FBf0d2bA55B2fa120C5e4c822F41` |
| PancakeSwap | V3 | `0x1b81D678ffb9C0263b24A97847620C99d213eB14` |

### BNB Chain
| DEX | Type | Router |
|-----|------|--------|
| PancakeSwap V2 | V2 | `0x10ED43C718714eb63d5aA57B78B54704E256024E` |
| PancakeSwap V3 | V3 | `0x1b81D678ffb9C0263b24A97847620C99d213eB14` |
| Uniswap V3 | V3 | `0xB971eF87ede56355EEb5D4471813675288b3836F` |
| SushiSwap | V2 | `0x1b02dA8Cb0d097eB8D57A175b88be72482611bf3` |
| BiSwap | V2 | `0x3a6d8cA8D877300e4770909a9046C64D33d58014` |
| MDEX | V2 | `0x1d309Ef09009776fA983437f991C25F693705758` |
| BabySwap | V2 | `0x325E343f1dE602396E256B67eFd1F61C3A6B38Bd` |

## ⚙️ Configuration

Edit `config/config.yaml`:

```yaml
chains:
  base:
    rpc_url: ${BASE_RPC_URL}
    chain_id: 8453
    dexes:
      uniswap_v3:
        name: "Uniswap V3"
        type: "v3"
        factory: "0x33128a8fC17869897dcE68Ed026d694621f6FDfD"
        router: "0x2626664c2603336E57B271c5C0b26F421741e481"

risk:
  min_trade_size_usd: 100
  max_trade_size_usd: 50000
  max_portfolio_risk_pct: 5
  daily_loss_limit_usd: 500
  min_liquidity_usd: 35000  # $35k minimum
```

## 🎯 CLI Commands

```bash
arb setup           # Setup wizard
arb test            # Test connections
arb discover        # Discover pools
arb scan            # Find arbitrage opportunities
arb triangular      # Find triangular arbitrage
arb flash-loan      # Execute flash loan arbitrage
arb mev-protect     # MEV protection
arb gas             # Gas information
arb start           # Start bot
arb status          # Show status
arb history         # Show trade history
arb reset           # Reset data
```

## 📁 Project Structure

```
dex-arbitrage-bot/
├── abis/               # Contract ABIs
├── config/             # Configuration management
├── core/               # Core modules
│   ├── bot.py          # Bot orchestrator
│   ├── executor.py     # Trade execution
│   ├── gas_optimizer.py # Gas optimization
│   ├── logger.py       # Logging
│   ├── pool_discovery.py # Pool discovery
│   ├── risk.py         # Risk management
│   ├── scanner.py      # Opportunity scanner
│   ├── triangular_arb.py # Triangular arbitrage
│   └── wallet.py       # Wallet management
├── contracts/          # Solidity contracts
├── flashloans/         # Flash loan module
├── mev/                # MEV protection
├── cli/                # CLI interface
├── data/               # Local database
└── logs/               # Log files
```

## ⚠️ Disclaimer

**This software is for educational purposes only. Use at your own risk.**

- Cryptocurrency trading involves significant risk
- You can lose all your invested capital
- Past performance does not guarantee future results
- The authors are not responsible for any financial losses
- Always test in dry-run mode first
- Never invest more than you can afford to lose

## 📈 Performance Tips

1. **Use Fast RPC** - Get a dedicated RPC endpoint (Alchemy, QuickNode)
2. **Monitor Gas** - Wait for low gas periods
3. **Flash Loans** - Start with flash loans to minimize capital risk
4. **MEV Protection** - Always use Flashbots for large trades
5. **Liquidity Filter** - Keep $35k minimum to avoid slippage
6. **Multiple Chains** - Diversify across BASE and BNB Chain

## 🤝 Contributing

Contributions are welcome! Please read our contributing guidelines.

## 📜 License

MIT License - see LICENSE file for details.

## 🔗 Links

- [GitHub Repository](https://github.com/sherwoodexfinance/dex-arbitrage-bot)
- [Improvement Roadmap](IMPROVEMENTS.md)
- [Contributing Guidelines](CONTRIBUTING.md)

---

**Built with ❤️ for the DeFi community**
