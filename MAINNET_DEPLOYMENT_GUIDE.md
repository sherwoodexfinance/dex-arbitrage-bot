# 🚀 MAINNET DEPLOYMENT GUIDE - BASE & BNB CHAIN

**Deploy to PRODUCTION (REAL MONEY) - Step-by-Step Guide**

---

## ⚠️ CRITICAL WARNINGS - READ BEFORE STARTING

### 🔴 YOU ARE DEPLOYING TO MAINNET:
- ✅ This guide is for **PRODUCTION** blockchain
- ⚠️ You will spend **REAL ETH/BNB** on gas
- ⚠️ You will execute **REAL TRANSACTIONS**
- ⚠️ **$20-50** recommended for gas on each chain
- ⚠️ Start with **$10-100** trading amounts

### ✅ SAFETY CHECKS:
- [ ] You have **backup** of your private keys
- [ ] You have **tested** on testnet (optional but recommended)
- [ ] You understand **all risks** of DeFi trading
- [ ] You have **checked** contract code
- [ ] You start with **small amounts** first

---

## 📋 PREREQUISITES

### Required:
1. ✅ **Private Key** for wallet with ETH/BNB
2. ✅ **RPC Endpoints** (Alchemy, QuickNode, or public)
3. ✅ **$20-50 ETH** on BASE for gas
4. ✅ **$20-50 BNB** on BNB Chain for gas
5. ✅ **Telegram Bot Token** (optional, for alerts)

### Recommended:
1. ⭐ **Dedicated RPC** (Alchemy/QuickNode) - faster execution
2. ⭐ **Hardware Wallet** - extra security
3. ⭐ **Testnet Testing** - practice first

---

## 🔧 STEP 1: SETUP ENVIRONMENT (5 minutes)

### 1.1 Create .env File

```bash
cd /home/workspace/arbitrage_bot
nano .env
```

### 1.2 Add Your Keys:

```env
# ================================
# BASE CHAIN (Ethereum L2)
# ================================
BASE_RPC_URL=https://mainnet.base.org
BASE_PRIVATE_KEY=0x...your_private_key_here

# Alternative: Use Alchemy/QuickNode for faster RPC
# BASE_RPC_URL=https://base-mainnet.g.alchemy.com/v2/YOUR_API_KEY

# ================================
# BNB CHAIN (BSC)
# ================================
BNB_RPC_URL=https://bsc-dataseed.binance.org
BNB_PRIVATE_KEY=0x...your_private_key_here

# Alternative: Use dedicated RPC
# BNB_RPC_URL=https://bnb-mainnet.g.alchemy.com/v2/YOUR_API_KEY

# ================================
# TELEGRAM ALERTS (Optional)
# ================================
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here

# ================================
# SETTINGS
# ================================
DRY_RUN=true
LOG_LEVEL=INFO
REQUEST_TIMEOUT=30
```

### 1.3 Save and Exit:
- Press `Ctrl+X`
- Press `Y`
- Press `Enter`

---

## ✅ STEP 2: TEST CONNECTIONS (2 minutes)

### 2.1 Test BASE Connection:

```bash
arb test --chain base
```

**Expected Output:**
```
✓ Connected to BASE
✓ Chain ID: 8453
✓ Latest Block: 12345678
✓ Gas Price: 0.001 Gwei
✓ Wallet: 0x742d... (Balance: 0.05 ETH)
```

### 2.2 Test BNB Connection:

```bash
arb test --chain bnb
```

**Expected Output:**
```
✓ Connected to BNB Chain
✓ Chain ID: 56
✓ Latest Block: 34567890
✓ Gas Price: 3 Gwei
✓ Wallet: 0x742d... (Balance: 0.1 BNB)
```

### 2.3 If Failed:
- ❌ Check your RPC URL
- ❌ Check your private key format (must start with 0x)
- ❌ Check you have ETH/BNB for gas

---

## 🔍 STEP 3: DISCOVER POOLS (10-30 minutes)

### 3.1 Discover BASE Pools:

```bash
arb discover --chain base
```

**This will:**
- Scan all DEX factories
- Find pools with >$35k liquidity
- Store in `data/base_pools.db`
- Take 10-30 minutes

**Expected Output:**
```
Scanning Uniswap V3 on BASE...
Found 234 pools
Scanning BaseSwap...
Found 567 pools
Scanning Aerodrome...
Found 890 pools
...
Total pools discovered: 2,345
High liquidity pools (>$35k): 1,234
```

### 3.2 Discover BNB Pools:

```bash
arb discover --chain bnb
```

**Same process for BNB Chain**

---

## 📊 STEP 4: SCAN OPPORTUNITIES (2-5 minutes)

### 4.1 Scan BASE for Arbitrage:

```bash
arb scan --chain base --min-profit 5
```

**Expected Output:**
```
Scanning 1,234 pools...
Found 12 arbitrage opportunities

Top 5 Opportunities:
┌─────────────────────┬──────────┬──────────┬───────────┬──────────┐
│ Pair                │ Buy DEX  │ Sell DEX │ Profit    │ Profit % │
├─────────────────────┼──────────┼──────────┼───────────┼──────────┤
│ WETH/USDC           │ Uniswap  │ BaseSwap │ $12.50    │ 0.50%    │
│ USDC/DAI            │ Aerodrom │ Sushi    │ $8.30     │ 0.33%    │
│ WETH/USDbC          │ BaseSwap │ Uniswap  │ $7.20     │ 0.29%    │
└─────────────────────┴──────────┴──────────┴───────────┴──────────┘
```

### 4.2 Scan BNB for Arbitrage:

```bash
arb scan --chain bnb --min-profit 5
```

### 4.3 Scan for Triangular Arbitrage (Advanced):

```bash
arb triangular --chain base --min-profit 10
```

**Expected Output:**
```
Scanning for triangular paths...
Found 8 profitable triangular paths

Top 3 Paths:
┌────────────────────────────────┬───────────┬──────────┐
│ Path                           │ Profit    │ Gas Est. │
├────────────────────────────────┼───────────┼──────────┤
│ WETH → USDC → DAI → WETH       │ $18.50    │ $4.20    │
│ USDC → WETH → USDT → USDC      │ $15.20    │ $3.80    │
│ DAI → USDC → WETH → DAI        │ $12.80    │ $3.50    │
└────────────────────────────────┴───────────┴──────────┘
```

---

## 💰 STEP 5: FLASH LOAN SETUP (5 minutes)

### 5.1 Choose Your Strategy:

#### OPTION A: Simple Flash Loan (Recommended First)
- **Pros:** Simple, easy to test, low gas
- **Cons:** Limited opportunities
- **Best for:** First time, learning

#### OPTION B: Triangular Flash Loan (Advanced)
- **Pros:** Higher profit potential, less competition
- **Cons:** Higher gas, more complex
- **Best for:** After mastering simple arbitrage

### 5.2 Check Aave V3 Availability:

```bash
arb flash-loan --help
```

**Supported on BASE:**
- ✅ Aave V3 Pool: `0x3686e0F0a7293ADd729f74A3b2Bf5FdD8a7F5F4E`
- ✅ Flash loan fee: 0.09%
- ✅ Available assets: WETH, USDC, USDbC, DAI

**Supported on BNB Chain:**
- ✅ Aave V3 Pool: `0x4F01AeD16D97E3aB5ab2B501154DC9bb0F1A5A2C`
- ✅ Flash loan fee: 0.09%
- ✅ Available assets: WBNB, USDC, USDT, BUSD

---

## 🚀 STEP 6: DRY-RUN FLASH LOAN (2 minutes)

### 6.1 Test Flash Loan on BASE (DRY-RUN):

```bash
arb flash-loan \\
  --asset 0x4200000000000000000000000000000000000006 \\
  --amount 10 \\
  --provider aave \\
  --dry-run
```

**This will:**
- ✅ Simulate borrowing 10 WETH
- ✅ Calculate fees and gas
- ✅ Estimate profit
- ✅ **NO REAL TRANSACTION**

**Expected Output:**
```
💰 Flash Loan Simulation
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Asset: WETH (0x4200...0006)
Amount: 10 WETH
Provider: Aave V3

Profitability Analysis:
  Borrow Amount: 10.00 WETH ($25,000)
  Flash Loan Fee: 0.009 WETH ($22.50)
  Est. Gas Cost: 0.015 ETH ($52.50)
  
  Est. Arbitrage Profit: $85.00
  Net Profit After Costs: $10.00
  
✓ DRY RUN SUCCESSFUL
✓ Would execute flash loan if --live flag used
```

### 6.2 Test Different Amounts:

```bash
# Test 1 WETH
arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1 --dry-run

# Test 50 WETH
arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 50 --dry-run

# Test 100 WETH
arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 100 --dry-run
```

---

## 🔥 STEP 7: DEPLOY SMART CONTRACT (10-15 minutes)

### 7.1 Why Deploy Contract?

Flash loans require a **smart contract** to:
1. ✅ Receive the flash loan
2. ✅ Execute arbitrage atomically
3. ✅ Repay loan + fee in same transaction
4. ✅ Keep the profit

### 7.2 Deploy Using Hardhat (Recommended):

```bash
# Install Hardhat
npm install -g hardhat

# Go to contracts directory
cd contracts

# Install dependencies
npm install

# Deploy to BASE mainnet
npx hardhat run scripts/deploy.js --network base

# Deploy to BNB mainnet
npx hardhat run scripts/deploy.js --network bsc
```

### 7.3 Alternative: Deploy Using Remix (Easier):

1. **Open Remix IDE:** https://remix.ethereum.org
2. **Create new file:** `FlashLoanArbitrage.sol`
3. **Copy contract:** From `/home/workspace/arbitrage_bot/contracts/FlashLoanArbitrage.sol`
4. **Compile:** Using Solidity 0.8.19
5. **Deploy:**
   - Environment: "Injected Provider - MetaMask"
   - Select BASE or BSC network in MetaMask
   - Deploy with Aave Pool address
6. **Save address:** Copy deployed contract address

### 7.4 Save Contract Address:

```bash
# Add to config.yaml
nano config/config.yaml

# Add under each chain:
chains:
  base:
    flash_loan_contract: "0xYourContractAddressHere"
  bnb:
    flash_loan_contract: "0xYourContractAddressHere"
```

### 7.5 Fund Contract:

```bash
# Send 0.05 ETH to contract for gas
# From your wallet to contract address
```

---

## 💸 STEP 8: FIRST REAL FLASH LOAN (1 minute)

### 8.1 Execute on BASE (START SMALL!):

```bash
arb flash-loan \\
  --asset 0x4200000000000000000000000000000000000006 \\
  --amount 1 \\
  --provider aave \\
  --path 0x4200000000000000000000000000000000000006 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 \\
  --router 0x2626664c2603336E57B271c5C0b26F421741e481 0x327Df1E6de05895d2ab08513aaDD9313Fe505d86
```

**NO --dry-run flag = REAL EXECUTION!**

### 8.2 Monitor Transaction:

```bash
# Watch for confirmation
# Check your wallet balance
# Verify profit
```

### 8.3 Check Result:

**Success:**
```
✓ Flash loan executed successfully!
  Amount borrowed: 1 WETH
  Amount repaid: 1.0009 WETH
  Profit: $5.20
  Gas used: 450,000
  Transaction: 0xabc123...
```

**Failure:**
```
✗ Flash loan failed
  Reason: Insufficient profit after fees
  No funds lost (transaction reverted)
```

---

## 📊 STEP 9: RUN BOT CONTINUOUSLY (Optional)

### 9.1 Start Bot in Auto Mode:

```bash
# Start on BASE only
arb start --chain base --min-profit 5 --dry-run

# Start on BNB only
arb start --chain bnb --min-profit 5 --dry-run

# Start on both chains
arb start --min-profit 5 --dry-run
```

### 9.2 Go Live:

```bash
# Remove --dry-run for real trading
arb start --chain base --min-profit 5 --live
```

### 9.3 Monitor:

```bash
# Check status
arb status

# View history
arb history

# View logs
tail -f logs/arbitrage.log
```

---

## 🎯 QUICK REFERENCE - COMMAND SEQUENCE

### Complete Setup (30-60 min):

```bash
# 1. Setup environment
nano .env

# 2. Test connections
arb test --chain base
arb test --chain bnb

# 3. Discover pools
arb discover --chain base
arb discover --chain bnb

# 4. Scan opportunities
arb scan --chain base --min-profit 5
arb scan --chain bnb --min-profit 5

# 5. Test flash loan
arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 10 --dry-run

# 6. Deploy contract (choose one)
#    Option A: Hardhat
npx hardhat run scripts/deploy.js --network base
#    Option B: Remix IDE

# 7. Execute first flash loan
arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1

# 8. Start bot
arb start --chain base --min-profit 5
```

---

## ⚠️ RISK MANAGEMENT

### Daily Limits:
```yaml
risk:
  max_trade_size_usd: 50000      # Max single trade
  max_portfolio_risk_pct: 5       # Max 5% of portfolio
  daily_loss_limit_usd: 500       # Halt if lost $500
  min_profit_usd: 5               # Min $5 profit per trade
  cooldown_seconds: 30            # Wait 30s between trades
```

### Safety Tips:
1. ✅ Start with **small amounts** ($10-100)
2. ✅ Test **dry-run** first
3. ✅ Monitor **gas prices**
4. ✅ Set **daily limits**
5. ✅ Use **stop-loss**
6. ✅ Keep **backup funds**

---

## 📞 TROUBLESHOOTING

### Connection Failed:
```bash
# Check RPC
curl -X POST -H "Content-Type: application/json" \\
  --data '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' \\
  https://mainnet.base.org

# Check private key format
echo $BASE_PRIVATE_KEY | wc -c  # Should be 66+ characters
```

### No Opportunities Found:
- Increase `--min-profit` threshold
- Wait for market volatility
- Check pool liquidity
- Try different token pairs

### Transaction Failed:
- Check gas price (may be too low)
- Check slippage tolerance
- Check pool liquidity
- Check contract has enough ETH for gas

---

## 🎓 NEXT STEPS AFTER FIRST TRADE

1. **Analyze Results:**
   - Check actual vs expected profit
   - Review gas costs
   - Understand what worked

2. **Optimize:**
   - Adjust min profit threshold
   - Try different tokens
   - Optimize gas settings

3. **Scale Up:**
   - Increase trade size gradually
   - Add more token pairs
   - Enable triangular arbitrage

4. **Automate:**
   - Start bot continuously
   - Set up alerts
   - Monitor performance

---

## ✅ SUCCESS CHECKLIST

Before first real trade:

- [ ] .env configured with real keys
- [ ] Connections tested successfully
- [ ] Pools discovered on both chains
- [ ] Opportunities scanned
- [ ] Dry-run flash loan successful
- [ ] Smart contract deployed
- [ ] Contract funded with gas ETH/BNB
- [ ] Risk limits configured
- [ ] Ready for first trade!

---

## 🚀 READY TO START?

**Execute this NOW:**

```bash
# STEP 1: Create .env
nano .env

# Add your keys and save

# STEP 2: Test connection
arb test --chain base

# If successful, continue to STEP 3!
```

---

**Good luck with your first flash loan! 🎉**

Remember: Start small, test everything, and never risk more than you can afford to lose!