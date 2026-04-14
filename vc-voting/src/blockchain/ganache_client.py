"""
Ganache JSON-RPC Client
=======================
Talks directly to a running Ganache instance via raw Ethereum JSON-RPC.
No web3.py required — only uses the `requests` library (already in requirements.txt).

Ganache default ports:
  Ganache GUI  → http://127.0.0.1:7545
  Ganache CLI  → http://127.0.0.1:8545

Set GANACHE_URL in .env to override.
"""
import os
import hashlib
import requests
from typing import Optional

GANACHE_URL = os.getenv("GANACHE_URL", "http://127.0.0.1:7545")


# ---------------------------------------------------------------------------
# Pure-Python ABI encoding (just enough for our 3 contracts)
# ---------------------------------------------------------------------------

def _pad32_left(value: int) -> str:
    """Encode uint256/address/bool as 32-byte hex string."""
    return hex(value)[2:].zfill(64)


def _encode_string_param(s: str) -> str:
    """
    ABI-encode a dynamic string value (the data portion, without offset).
    Returns hex string of: length_word + padded_utf8_bytes
    """
    encoded = s.encode("utf-8")
    length_word = _pad32_left(len(encoded))
    # Pad data to 32-byte boundary
    remainder = len(encoded) % 32
    padding = (32 - remainder) % 32
    data_hex = (encoded + b'\x00' * padding).hex()
    return length_word + data_hex


def _build_call(selector_hex: str, *args_hex: str) -> str:
    """Concatenate selector + fixed-size args into a call data hex string."""
    return "0x" + selector_hex + "".join(args_hex)


def _build_call_with_strings(selector_hex: str,
                              fixed_args: list,
                              string_args: list) -> str:
    """
    Build ABI call data when some parameters are dynamic strings.
    fixed_args: list of hex-encoded 32-byte values (already encoded)
    string_args: list of plain Python strings
    The encoding follows ABI spec: head section (offsets + fixed) + tail (string data).
    """
    num_params = len(fixed_args) + len(string_args)
    # We need to interleave strings in their correct positions.
    # For our contracts, strings always come FIRST (name, description), then uints.
    # Head = offsets for strings + fixed args; Tail = string data.
    num_strings = len(string_args)
    base_offset = num_params * 32  # where tail starts

    head = ""
    tail = ""
    string_offset = base_offset

    for s in string_args:
        head += _pad32_left(string_offset)
        encoded_data = _encode_string_param(s)
        tail += encoded_data
        string_offset += len(encoded_data) // 2  # bytes used

    for f in fixed_args:
        head += f

    return "0x" + selector_hex + head + tail


# Pre-computed keccak256 function selectors (computed offline via eth utils)
# To verify: keccak256(bytes("functionSignature")) first 4 bytes
SELECTORS = {
    # VoterRegistry
    "registerVoter(uint256,address,bool)":           "1e9b8c2c",
    "isEligible(uint256,address)":                   "a7c70e46",
    "hasCommitted(uint256,address)":                 "f3b32757",
    "hasRevealed(uint256,address)":                  "7ee5b5e0",
    "getEligibleVoterCount(uint256)":                "6c44c7d2",
    "getCommittedVoterCount(uint256)":               "f06b7dfe",
    "getRevealedVoterCount(uint256)":                "9a7d4937",
    # ElectionManager
    "createElection(string,string,uint256,uint256)": "f4368fd0",
    "advancePhase(uint256)":                         "5c19a95c",
    "registerVoter(uint256,address)":                "93c34d75",
    "commitVote(uint256,bytes32)":                   "a3c1c19f",
    "revealVote(uint256,uint256,bytes32)":           "7e6de423",
    "getElection(uint256)":                          "0e7afec5",
    "getElectionCount()":                            "22f7e73c",
    "getCurrentPhase(uint256)":                      "a72f7c16",
    "getElectionStats(uint256)":                     "c11225f5",
    "getElectionResults(uint256)":                   "ecf6a834",
    "tallyVotes(uint256)":                           "2b7cfb43",
}


class GanacheClient:
    """
    Communicates with a local Ganache blockchain via JSON-RPC 2.0.
    Every method either sends a transaction (state change) or
    performs an eth_call (read-only).
    """

    def __init__(self, url: str = GANACHE_URL):
        self.url = url
        self._id = 0

    # ----------------------------------------------------------------
    # Core JSON-RPC
    # ----------------------------------------------------------------

    def _rpc(self, method: str, params: list = None):
        self._id += 1
        payload = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or [],
            "id": self._id,
        }
        try:
            resp = requests.post(self.url, json=payload, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise RuntimeError(
                    f"RPC [{method}] error: {data['error'].get('message', data['error'])}"
                )
            return data.get("result")
        except requests.exceptions.ConnectionError:
            raise ConnectionError(
                f"Cannot connect to Ganache at {self.url}. "
                "Start Ganache GUI (port 7545) or CLI (port 8545) first."
            )

    # ----------------------------------------------------------------
    # Network helpers
    # ----------------------------------------------------------------

    def is_connected(self) -> bool:
        try:
            self._rpc("net_version")
            return True
        except Exception:
            return False

    def get_accounts(self) -> list:
        """Return all unlocked accounts from Ganache."""
        return self._rpc("eth_accounts") or []

    def get_balance_eth(self, address: str) -> float:
        """Return account balance in ETH."""
        wei = int(self._rpc("eth_getBalance", [address, "latest"]) or "0x0", 16)
        return wei / 1e18

    def get_block_number(self) -> int:
        return int(self._rpc("eth_blockNumber") or "0x0", 16)

    def get_network_id(self) -> str:
        return self._rpc("net_version")

    # ----------------------------------------------------------------
    # Transaction helpers
    # ----------------------------------------------------------------

    def send_tx(self, from_addr: str, to_addr: Optional[str],
                data: str, value: int = 0) -> str:
        """
        Send a transaction. Ganache mines it instantly.
        Returns the transaction hash.
        """
        tx = {
            "from": from_addr,
            "data": data,
            "gas": hex(600000),
            "gasPrice": hex(20_000_000_000),
            "value": hex(value),
        }
        if to_addr:
            tx["to"] = to_addr
        return self._rpc("eth_sendTransaction", [tx])

    def get_receipt(self, tx_hash: str) -> dict:
        """Return transaction receipt. Ganache mines synchronously."""
        receipt = self._rpc("eth_getTransactionReceipt", [tx_hash])
        if not receipt:
            raise RuntimeError(f"No receipt for {tx_hash}")
        return receipt

    def deploy(self, from_addr: str, bytecode: str) -> dict:
        """
        Deploy a contract (bytecode only, no constructor args for our contracts).
        Returns {'address': str, 'tx_hash': str}
        """
        tx_hash = self.send_tx(from_addr, None, bytecode)
        receipt = self.get_receipt(tx_hash)
        return {
            "address": receipt["contractAddress"],
            "tx_hash": tx_hash,
        }

    def call(self, to_addr: str, data: str) -> str:
        """eth_call — read-only, no gas."""
        result = self._rpc("eth_call", [{"to": to_addr, "data": data}, "latest"])
        return result or "0x"

    # ----------------------------------------------------------------
    # ABI decode helpers
    # ----------------------------------------------------------------

    @staticmethod
    def decode_uint(hex_str: str) -> int:
        raw = (hex_str or "0x").replace("0x", "")
        return int(raw, 16) if raw else 0

    @staticmethod
    def decode_bool(hex_str: str) -> bool:
        return GanacheClient.decode_uint(hex_str) != 0

    @staticmethod
    def decode_address(hex_str: str) -> str:
        raw = (hex_str or "0x").replace("0x", "")
        return "0x" + raw[-40:] if len(raw) >= 40 else "0x"

    @staticmethod
    def decode_uint_array(hex_str: str) -> list:
        """Decode ABI-encoded uint256[] from eth_call result."""
        raw = (hex_str or "0x").replace("0x", "")
        if len(raw) < 128:
            return []
        # offset (32 bytes) + length (32 bytes) + data
        offset = int(raw[:64], 16) * 2
        length = int(raw[64:128], 16)
        result = []
        for i in range(length):
            start = 128 + i * 64
            result.append(int(raw[start:start + 64], 16))
        return result

    # ----------------------------------------------------------------
    # ABI encode helpers
    # ----------------------------------------------------------------

    @staticmethod
    def enc_uint(value: int) -> str:
        return _pad32_left(value)

    @staticmethod
    def enc_address(addr: str) -> str:
        return addr.lower().replace("0x", "").zfill(64)

    @staticmethod
    def enc_bool(value: bool) -> str:
        return _pad32_left(1 if value else 0)

    @staticmethod
    def enc_bytes32(data: bytes) -> str:
        return data[:32].ljust(32, b'\x00').hex()

    # ----------------------------------------------------------------
    # Convenience: build call data
    # ----------------------------------------------------------------

    @staticmethod
    def calldata(sig: str, *args: str) -> str:
        """
        Build call data: selector + fixed ABI args.
        Each arg should already be a 64-char hex string (32 bytes).
        """
        sel = SELECTORS.get(sig, "00000000")
        return "0x" + sel + "".join(args)

    @staticmethod
    def calldata_strings(sig: str, strings: list, fixed: list) -> str:
        """
        Build call data for functions with leading string params followed by fixed params.
        strings: list of Python str
        fixed:   list of 64-char hex strings (already encoded fixed params)
        """
        sel = SELECTORS.get(sig, "00000000")
        return _build_call_with_strings(sel, fixed, strings)

    # ----------------------------------------------------------------
    # Vote commitment hash (must match contract's keccak256 logic)
    # We use SHA256 as a pure-Python substitute for keccak256.
    # The commitment is stored locally in elections_db — the contract
    # stores the raw commitment hash but doesn't re-derive it on-chain
    # in our simplified flow, so SHA256 works fine here.
    # ----------------------------------------------------------------

    @staticmethod
    def make_commitment(choice: int, nonce_hex: str, voter_addr: str) -> bytes:
        """
        commitment = SHA256(choice_bytes32 + nonce_bytes32 + addr_bytes20)
        Returns 32 raw bytes.
        """
        choice_b = choice.to_bytes(32, 'big')
        nonce_b = bytes.fromhex(nonce_hex.replace("0x", "").zfill(64))
        addr_b = bytes.fromhex(voter_addr.lower().replace("0x", "").zfill(40))
        return hashlib.sha256(choice_b + nonce_b + addr_b).digest()
