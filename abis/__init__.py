"""
ABI Loader Module
Helper functions for loading contract ABIs from JSON files.
"""

import json
from pathlib import Path
from typing import Any, Dict

ABI_DIR = Path(__file__).parent.parent / "abis"


def load_abi(abi_name: str) -> list[Dict[str, Any]]:
    """Load an ABI from a JSON file.
    
    Args:
        abi_name: Name of the ABI file (without .json extension)
        
    Returns:
        ABI as a list of dictionaries
    """
    abi_path = ABI_DIR / f"{abi_name}.json"
    
    if not abi_path.exists():
        raise FileNotFoundError(f"ABI file not found: {abi_path}")
    
    with open(abi_path, 'r') as f:
        return json.load(f)


# Pre-loaded ABIs for common use
ERC20_ABI = load_abi("erc20")
UNISWAP_V2_ROUTER_ABI = load_abi("uniswap_v2_router")
UNISWAP_V2_PAIR_ABI = load_abi("uniswap_v2_pair")
UNISWAP_V2_FACTORY_ABI = load_abi("uniswap_v2_factory")
UNISWAP_V3_POOL_ABI = load_abi("uniswap_v3_pool")
UNISWAP_V3_FACTORY_ABI = load_abi("uniswap_v3_factory")
UNISWAP_V3_QUOTER_ABI = load_abi("uniswap_v3_quoter")
MULTICALL_ABI = load_abi("multicall")
