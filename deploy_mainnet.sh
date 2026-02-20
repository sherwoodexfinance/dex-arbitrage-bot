#!/bin/bash

# ========================================
# ONE-COMMAND MAINNET DEPLOYMENT
# ========================================

echo "🚀 Starting Mainnet Deployment..."
echo ""

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Step 1: Check .env
echo -e "${CYAN}Step 1: Checking configuration...${NC}"
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}Creating .env from template...${NC}"
    cp .env.example .env
    echo -e "${RED}⚠️  Please edit .env with your private keys!${NC}"
    echo -e "${CYAN}Run: nano .env${NC}"
    exit 1
fi

if grep -q "your_private_key_here" .env; then
    echo -e "${RED}❌ Please configure .env with your private keys first!${NC}"
    echo -e "${CYAN}Run: nano .env${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Configuration found${NC}"
echo ""

# Step 2: Test imports
echo -e "${CYAN}Step 2: Testing imports...${NC}"
python3 -c "
from core import ArbitrageBot, Wallet, RiskManager, TradeExecutor
from flashloans import FlashLoanManager, FlashLoanProvider
from mev import MEVProtector
print('✓ All imports successful')
" 2>&1

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ Import error! Check installation.${NC}"
    exit 1
fi
echo ""

# Step 3: Test network
echo -e "${CYAN}Step 3: Testing network connection...${NC}"
python3 -c "
from web3 import Web3
w3 = Web3(Web3.HTTPProvider('https://mainnet.base.org'))
if w3.is_connected():
    print(f'✓ BASE connected - Block {w3.eth.block_number}')
else:
    print('✗ BASE connection failed')
    exit(1)
" 2>&1

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ Network error! Check internet connection.${NC}"
    exit 1
fi
echo ""

# Step 4: Test wallet
echo -e "${CYAN}Step 4: Testing wallet connection...${NC}"
python3 -c "
import os
from web3 import Web3
from eth_account import Account
from dotenv import load_dotenv

load_dotenv()
key = os.getenv('BASE_PRIVATE_KEY', '')
if not key or key == 'your_private_key_here_without_0x_prefix':
    print('✗ Private key not configured')
    exit(1)

account = Account.from_key(key if key.startswith('0x') else f'0x{key}')
w3 = Web3(Web3.HTTPProvider('https://mainnet.base.org'))
balance = w3.eth.get_balance(account.address)
balance_eth = w3.from_wei(balance, 'ether')

print(f'✓ Wallet: {account.address}')
print(f'✓ Balance: {balance_eth:.4f} ETH')

if balance_eth < 0.01:
    print(f'⚠️  Low balance! Need at least 0.01 ETH for gas')
    print(f'   Bridge ETH: https://bridge.base.org')
    exit(1)
" 2>&1

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ Wallet error! Check private key and balance.${NC}"
    exit 1
fi
echo ""

# Step 5: Ready!
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}🎉 DEPLOYMENT SUCCESSFUL!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "${CYAN}You're ready to execute your first flash loan!${NC}"
echo ""
echo -e "${YELLOW}Commands:${NC}"
echo ""
echo -e "  ${CYAN}# Dry-run (NO REAL MONEY):${NC}"
echo "  arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1 --provider aave --dry-run"
echo ""
echo -e "  ${CYAN}# Real execution (REAL MONEY):${NC}"
echo "  arb flash-loan --asset 0x4200000000000000000000000000000000000006 --amount 1 --provider aave"
echo ""
echo -e "  ${CYAN}# Scan for opportunities:${NC}"
echo "  arb scan --chain base --min-profit 5"
echo ""
echo -e "  ${CYAN}# Start automated bot:${NC}"
echo "  arb start --live"
echo ""
echo -e "${GREEN}Good luck! 🚀${NC}"
