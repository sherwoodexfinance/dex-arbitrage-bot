"""
Wallet & Key Manager Module
Secure private key management with encryption at rest.
"""

import asyncio
import os
import sys
from pathlib import Path
from typing import Optional
from decimal import Decimal
from threading import Lock

from cryptography.fernet import Fernet
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import ContractLogicError

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from abis import ERC20_ABI


class WalletError(Exception):
    """Wallet-related errors."""
    pass


class NonceManager:
    """Thread-safe nonce management."""
    
    def __init__(self, initial_nonce: int):
        self._nonce = initial_nonce
        self._lock = Lock()
    
    def get_next(self) -> int:
        """Get next nonce atomically."""
        with self._lock:
            nonce = self._nonce
            self._nonce += 1
            return nonce
    
    def sync(self, current_nonce: int) -> None:
        """Sync nonce from blockchain."""
        with self._lock:
            self._nonce = max(self._nonce, current_nonce)


class Wallet:
    """Secure wallet management with encrypted keystore."""
    
    def __init__(self, w3: Web3, chain_id: int):
        self.w3 = w3
        self.chain_id = chain_id
        self._private_key: Optional[str] = None
        self._address: Optional[str] = None
        self._account: Optional[Account] = None
        self._nonce_manager: Optional[NonceManager] = None
        self._token_cache: dict[str, dict] = {}
    
    @property
    def address(self) -> str:
        """Get wallet address."""
        if self._address is None:
            raise WalletError("Wallet not initialized with private key")
        return self._address
    
    @property
    def is_initialized(self) -> bool:
        """Check if wallet is initialized."""
        return self._private_key is not None
    
    def load_private_key(
        self,
        private_key: Optional[str] = None,
        keystore_path: Optional[Path] = None,
        password: Optional[str] = None,
    ) -> str:
        """
        Load private key from various sources.
        Priority: direct key > keystore file > environment
        """
        if private_key:
            self._set_private_key(private_key)
            return private_key
        
        if keystore_path and keystore_path.exists():
            if not password:
                raise WalletError("Password required for encrypted keystore")
            private_key = self._decrypt_keystore(keystore_path, password)
            self._set_private_key(private_key)
            return private_key
        
        env_key = os.getenv('PRIVATE_KEY')
        if env_key:
            self._set_private_key(env_key)
            return env_key
        
        raise WalletError(
            "No private key provided. Set PRIVATE_KEY env var, "
            "provide keystore file with password, or pass key directly."
        )
    
    def _set_private_key(self, private_key: str) -> None:
        """Set and validate private key."""
        private_key = private_key.strip()
        if private_key.startswith('0x'):
            private_key = private_key[2:]
        
        if not len(private_key) == 64:
            raise WalletError("Invalid private key length")
        
        try:
            int(private_key, 16)
        except ValueError:
            raise WalletError("Invalid private key format")
        
        self._private_key = private_key
        self._account = Account.from_key(private_key)
        self._address = self._account.address
    
    def create_keystore(self, password: str, keystore_path: Path) -> None:
        """Create encrypted keystore file."""
        if not self._private_key:
            raise WalletError("No private key to encrypt")
        
        keystore_path.parent.mkdir(parents=True, exist_ok=True)
        
        key = Fernet.generate_key()
        fernet = Fernet(key)
        encrypted_key = fernet.encrypt(self._private_key.encode())
        
        with open(keystore_path, 'wb') as f:
            f.write(encrypted_key)
        
        key_file = keystore_path.with_suffix('.key')
        with open(key_file, 'wb') as f:
            f.write(key)
        
        os.chmod(keystore_path, 0o600)
        os.chmod(key_file, 0o600)
    
    def _decrypt_keystore(self, keystore_path: Path, password: str) -> str:
        """Decrypt private key from keystore."""
        key_file = keystore_path.with_suffix('.key')
        
        if not key_file.exists():
            raise WalletError("Keystore key file not found")
        
        with open(key_file, 'rb') as f:
            key = f.read()
        
        with open(keystore_path, 'rb') as f:
            encrypted_key = f.read()
        
        fernet = Fernet(key)
        private_key = fernet.decrypt(encrypted_key).decode()
        
        return private_key
    
    async def init_nonce(self) -> int:
        """Initialize nonce from blockchain."""
        if not self._address:
            raise WalletError("Wallet not initialized")
        
        nonce = await asyncio.to_thread(
            self.w3.eth.get_transaction_count, self._address
        )
        self._nonce_manager = NonceManager(nonce)
        return nonce
    
    def get_next_nonce(self) -> int:
        """Get next transaction nonce."""
        if not self._nonce_manager:
            raise WalletError("Nonce manager not initialized")
        return self._nonce_manager.get_next()
    
    async def get_native_balance(self) -> Decimal:
        """Get native token (ETH/BNB) balance."""
        balance_wei = await asyncio.to_thread(
            self.w3.eth.get_balance, self._address
        )
        return Decimal(str(self.w3.from_wei(balance_wei, 'ether')))
    
    async def get_token_balance(self, token_address: str) -> Decimal:
        """Get ERC-20 token balance."""
        token_address = Web3.to_checksum_address(token_address)
        contract = self.w3.eth.contract(
            address=token_address,
            abi=ERC20_ABI
        )
        
        decimals = await asyncio.to_thread(
            contract.functions.decimals().call
        )
        
        balance_raw = await asyncio.to_thread(
            contract.functions.balanceOf(self._address).call
        )
        
        return Decimal(str(balance_raw)) / Decimal(str(10 ** decimals))
    
    async def get_token_info(self, token_address: str) -> dict:
        """Get token information (symbol, decimals, etc.)."""
        if token_address.lower() in self._token_cache:
            return self._token_cache[token_address.lower()]
        
        token_address = Web3.to_checksum_address(token_address)
        contract = self.w3.eth.contract(
            address=token_address,
            abi=ERC20_ABI
        )
        
        symbol, decimals, name = await asyncio.gather(
            asyncio.to_thread(contract.functions.symbol().call),
            asyncio.to_thread(contract.functions.decimals().call),
            asyncio.to_thread(contract.functions.name().call),
        )
        
        info = {
            'address': token_address.lower(),
            'symbol': symbol,
            'decimals': decimals,
            'name': name,
        }
        
        self._token_cache[token_address.lower()] = info
        return info
    
    async def check_allowance(
        self,
        token_address: str,
        spender_address: str,
        amount: int
    ) -> bool:
        """Check if token allowance is sufficient."""
        token_address = Web3.to_checksum_address(token_address)
        spender_address = Web3.to_checksum_address(spender_address)
        
        contract = self.w3.eth.contract(
            address=token_address,
            abi=ERC20_ABI
        )
        
        allowance = await asyncio.to_thread(
            contract.functions.allowance(
                self._address,
                spender_address
            ).call
        )
        
        return allowance >= amount
    
    def build_approval_tx(
        self,
        token_address: str,
        spender_address: str,
        amount: int,
        nonce: int,
        gas_price: int,
    ) -> dict:
        """Build token approval transaction."""
        token_address = Web3.to_checksum_address(token_address)
        spender_address = Web3.to_checksum_address(spender_address)
        
        contract = self.w3.eth.contract(
            address=token_address,
            abi=ERC20_ABI
        )
        
        max_approval = 2**256 - 1
        
        tx = contract.functions.approve(
            spender_address,
            max_approval
        ).build_transaction({
            'from': self._address,
            'nonce': nonce,
            'gas': 100000,
            'gasPrice': gas_price,
            'chainId': self.chain_id,
        })
        
        return tx
    
    def sign_transaction(self, tx: dict) -> bytes:
        """Sign a transaction."""
        if not self._account:
            raise WalletError("Wallet not initialized")
        
        signed = self.w3.eth.account.sign_transaction(tx, self._private_key)
        return signed.rawTransaction
    
    async def send_transaction(self, signed_tx: bytes) -> str:
        """Send signed transaction and return tx hash."""
        tx_hash = await asyncio.to_thread(
            self.w3.eth.send_raw_transaction, signed_tx
        )
        return tx_hash.hex()
    
    async def wait_for_transaction(
        self,
        tx_hash: str,
        timeout: int = 120,
        poll_interval: float = 1.0
    ) -> dict:
        """Wait for transaction receipt."""
        receipt = await asyncio.to_thread(
            self.w3.eth.wait_for_transaction_receipt,
            tx_hash,
            timeout=timeout,
            poll_latency=poll_interval
        )
        return dict(receipt)
    
    def display_wallet_info(self) -> str:
        """Return formatted wallet information."""
        return f"""
Wallet Address: {self._address}
Chain ID: {self.chain_id}
"""


class WalletManager:
    """Manages wallets for multiple chains."""
    
    def __init__(self):
        self._wallets: dict[int, Wallet] = {}
    
    def get_wallet(self, chain_id: int, w3: Web3) -> Wallet:
        """Get or create wallet for a chain."""
        if chain_id not in self._wallets:
            self._wallets[chain_id] = Wallet(w3, chain_id)
        return self._wallets[chain_id]
    
    async def load_wallets(
        self,
        chains: dict,
        private_key: Optional[str] = None,
        keystore_path: Optional[Path] = None,
        password: Optional[str] = None,
    ) -> None:
        """Load wallet for all enabled chains."""
        for chain_name, chain_config in chains.items():
            if not chain_config.enabled:
                continue
            
            from web3 import Web3, AsyncWeb3
            
            w3 = Web3(Web3.HTTPProvider(chain_config.rpc_url))
            wallet = self.get_wallet(chain_config.chain_id, w3)
            
            if not wallet.is_initialized:
                wallet.load_private_key(
                    private_key=private_key,
                    keystore_path=keystore_path,
                    password=password,
                )
                await wallet.init_nonce()
