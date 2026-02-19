#!/usr/bin/env python3
"""
Arbitrage Bot Entry Point

Cross-DEX Arbitrage Bot for BASE and BNB Chain

Usage:
    python -m arbitrage_bot [COMMAND]

Commands:
    setup     Interactive setup wizard
    start     Start the bot
    status    Show configuration
    test      Test connections
    history   Show trade history
    pools     Show discovered pools
    reset     Reset bot state
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from arbitrage_bot.cli.main import app

if __name__ == "__main__":
    app()
