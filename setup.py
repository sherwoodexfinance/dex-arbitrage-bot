#!/usr/bin/env python3
"""Setup script for arbitrage bot."""

from setuptools import setup, find_packages

setup(
    name="arbitrage_bot",
    version="1.0.0",
    description="Cross-DEX Arbitrage Bot for BASE and BNB Chain",
    author="Arbitrage Bot Team",
    packages=find_packages(),
    install_requires=[
        "web3>=7.6.0",
        "eth-account>=0.13.5",
        "eth-utils>=5.1.0",
        "aiohttp>=3.9.5",
        "aiosqlite>=0.20.0",
        "typer>=0.12.5",
        "rich>=13.7.1",
        "python-dotenv>=1.0.1",
        "pydantic>=2.8.2",
        "pydantic-settings>=2.4.0",
        "PyYAML>=6.0.1",
        "cryptography>=42.0.8",
        "loguru>=0.7.2",
        "tenacity>=8.4.2",
    ],
    python_requires=">=3.11",
    entry_points={
        "console_scripts": [
            "arb=cli.main:app",
        ],
    },
)
