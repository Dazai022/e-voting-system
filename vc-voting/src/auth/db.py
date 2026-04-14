"""
Voter database for the integrated VC-MFA + Blockchain E-Voting system.
Stores voter credentials, VC shares, and blockchain wallet addresses.
"""
import json
import os
import hashlib
from typing import Optional

DB_FILE = os.path.join(os.path.dirname(__file__), "../../data/voters.json")


def init_db():
    os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
    if not os.path.exists(DB_FILE):
        with open(DB_FILE, 'w') as f:
            json.dump({}, f)


def save_voter(username: str, password: str, seed: int, s1_path: str,
               eth_address: str = None, vc_share2_hash: str = None, roles: list = None):
    """
    Save a new voter record. Stores:
    - Hashed password
    - DRBG seed (for VC share regeneration)
    - Path to server-side share 1
    - Ethereum wallet address (for on-chain voting)
    - SHA256 hash of share 2 (for tamper detection)
    - User roles (VOTER, ADMIN)
    """
    init_db()
    with open(DB_FILE, 'r') as f:
        db = json.load(f)

    pw_hash = hashlib.sha256(password.encode()).hexdigest()

    db[username] = {
        "password_hash": pw_hash,
        "seed": seed,
        "s1_path": s1_path,
        "eth_address": eth_address,
        "vc_share2_hash": vc_share2_hash,
        "vc_enrolled": True,
        "roles": roles or ["VOTER"],
    }

    with open(DB_FILE, 'w') as f:
        json.dump(db, f, indent=4)


def get_voter(username: str) -> Optional[dict]:
    init_db()
    with open(DB_FILE, 'r') as f:
        db = json.load(f)
    return db.get(username)


def get_all_voters() -> list:
    """Return all voter records from the database."""
    init_db()
    with open(DB_FILE, 'r') as f:
        db = json.load(f)
    return list(db.values())


def update_eth_address(username: str, eth_address: str):
    """Store the voter's Ethereum address after wallet creation."""
    init_db()
    with open(DB_FILE, 'r') as f:
        db = json.load(f)
    if username in db:
        db[username]["eth_address"] = eth_address
        with open(DB_FILE, 'w') as f:
            json.dump(db, f, indent=4)


def verify_password(stored_hash: str, input_password: str) -> bool:
    return hashlib.sha256(input_password.encode()).hexdigest() == stored_hash
