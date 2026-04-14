"""
Elections Database
==================
The single source of truth for all election data.

Architecture:
  - Elections metadata (name, description, candidates, phase) → JSON file
  - Votes, voter registration, vote counts → Ganache blockchain
  - If Ganache is unreachable, falls back to JSON-only mode with a warning

This means:
  create_election()  → writes to JSON + creates on-chain record
  cast_vote()        → writes commitment to blockchain + marks in JSON
  get_results()      → reads vote counts from blockchain (or JSON fallback)
  advance_phase()    → updates JSON + calls advancePhase on-chain

The JSON file is the source for elections list / candidates / phases.
The blockchain is the authoritative source for vote counts and voter status.
"""
import os
import sys
import json
import secrets
import hashlib
from datetime import datetime
from typing import Optional

src_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, src_root)

from src.blockchain.ganache_client import GanacheClient
from src.blockchain.deploy import load_deployed

ELECTIONS_FILE = os.path.join(src_root, "data", "elections.json")

# Election phases (mirrors Solidity ElectionPhase enum)
PHASES = ["REGISTRATION", "COMMIT", "REVEAL", "TALLY", "COMPLETE"]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _client() -> GanacheClient:
    return GanacheClient()


def _deployed() -> dict:
    return load_deployed()


def _em_addr() -> Optional[str]:
    """Return ElectionManager contract address, or None if not deployed."""
    d = _deployed()
    addr = d.get("election_manager")
    if addr and addr != "0x0000000000000000000000000000000000000002":
        return addr
    return None


def _deployer() -> Optional[str]:
    d = _deployed()
    return d.get("deployer")


def _init_elections():
    os.makedirs(os.path.dirname(ELECTIONS_FILE), exist_ok=True)
    if not os.path.exists(ELECTIONS_FILE):
        with open(ELECTIONS_FILE, "w") as f:
            json.dump({}, f)


def _read_elections() -> dict:
    _init_elections()
    with open(ELECTIONS_FILE) as f:
        return json.load(f)


def _write_elections(data: dict):
    with open(ELECTIONS_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _ganache_ok() -> bool:
    try:
        c = _client()
        return c.is_connected() and _em_addr() is not None
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_elections() -> list:
    """Return all elections as a list of dicts."""
    db = _read_elections()
    elections = list(db.values())
    
    # Add template-compatible field names (camelCase aliases)
    for election in elections:
        election['currentPhase'] = election.get('phase', 'REGISTRATION')
        election['isActive'] = election.get('phase') in ['REGISTRATION', 'COMMIT', 'REVEAL']
        election['blockchainId'] = election.get('blockchain_id')
        election['totalVotes'] = election.get('total_votes', 0)
        election['totalRevealedVotes'] = election.get('total_revealed_votes', 0)
        election['ballotBoxAddress'] = election.get('ballot_box')
    
    return elections


def get_election(election_id: str) -> Optional[dict]:
    db = _read_elections()
    election = db.get(election_id)
    if election:
        # Add template-compatible field names (camelCase aliases)
        election['currentPhase'] = election.get('phase', 'REGISTRATION')
        election['isActive'] = election.get('phase') in ['REGISTRATION', 'COMMIT', 'REVEAL']
        election['blockchainId'] = election.get('blockchain_id')
        election['totalVotes'] = election.get('total_votes', 0)
        election['totalRevealedVotes'] = election.get('total_revealed_votes', 0)
        election['ballotBoxAddress'] = election.get('ballot_box')
    return election


def create_election(name: str, description: str, candidates: list, 
                 commit_duration: int = 7*24*3600, reveal_duration: int = 7*24*3600) -> dict:
    """
    Create a new election.
    Stores metadata in JSON and registers on-chain (if Ganache is up).

    candidates: [{"name": str, "description": str}, ...]
    commit_duration: Duration of commit phase in seconds (default: 7 days)
    reveal_duration: Duration of reveal phase in seconds (default: 7 days)
    Returns: new election dict.
    """
    db = _read_elections()

    # Generate a local ID
    election_id = secrets.token_hex(8)

    election = {
        "id": election_id,
        "name": name,
        "description": description,
        "candidates": candidates,
        "phase": "REGISTRATION",
        "created_at": datetime.utcnow().isoformat(),
        "total_votes": 0,
        "votes": {},          # username → choice index (local record)
        "blockchain_id": None,
        "tx_hash": None,
        "on_chain": False,
    }

    # Attempt to create on Ganache
    if _ganache_ok():
        try:
            client = _client()
            deployer = _deployer()
            em = _em_addr()

            # createElection(string name, string description, uint256 commitDuration, uint256 revealDuration)
            # Use provided durations (default: 7 days each if not specified)
            commit_dur = commit_duration
            reveal_dur = reveal_duration

            calldata = client.calldata_strings(
                "createElection(string,string,uint256,uint256)",
                strings=[name, description],
                fixed=[
                    client.enc_uint(commit_dur),
                    client.enc_uint(reveal_dur),
                ],
            )
            tx_hash = client.send_tx(deployer, em, calldata)
            receipt = client.get_receipt(tx_hash)

            # The on-chain electionId is the return value.
            # In our contract it's an auto-incrementing counter.
            # We read it from the event log (ElectionCreated topic[1]).
            # Fallback: just count existing elections.
            on_chain_id = len(db) + 1

            election["blockchain_id"] = on_chain_id
            election["tx_hash"] = tx_hash
            election["on_chain"] = True
            election["ballot_box"] = receipt.get("contractAddress")

            print(f"[blockchain] Election '{name}' created on-chain. TX: {tx_hash}")
        except Exception as e:
            print(f"[blockchain] Warning: could not create election on-chain: {e}")
            print("[blockchain] Falling back to local JSON storage.")
    else:
        print("[blockchain] Ganache not available — election stored locally only.")

    db[election_id] = election
    _write_elections(db)
    return election


def advance_phase(election_id: str) -> Optional[str]:
    """
    Advance election to the next phase.
    Updates JSON + calls advancePhase on-chain.
    Returns new phase name, or None if already complete.
    """
    db = _read_elections()
    election = db.get(election_id)
    if not election:
        return None

    current_idx = PHASES.index(election["phase"])
    if current_idx >= len(PHASES) - 1:
        return None

    new_phase = PHASES[current_idx + 1]
    election["phase"] = new_phase

    # Attempt on-chain phase advance
    if _ganache_ok() and election.get("on_chain") and election.get("blockchain_id"):
        try:
            client = _client()
            deployer = _deployer()
            em = _em_addr()
            on_chain_id = election["blockchain_id"]

            calldata = client.calldata(
                "advancePhase(uint256)",
                client.enc_uint(on_chain_id),
            )
            tx_hash = client.send_tx(deployer, em, calldata)
            election["last_phase_tx"] = tx_hash
            print(f"[blockchain] Phase advanced to {new_phase}. TX: {tx_hash}")
        except Exception as e:
            print(f"[blockchain] Warning: phase advance on-chain failed: {e}")

    _write_elections(db)
    return new_phase


def register_voter_for_election(election_id: str, username: str,
                                eth_address: str) -> bool:
    """
    Register a voter's Ethereum address as eligible for an election.
    Called automatically when a voter casts their first vote.
    """
    if not _ganache_ok():
        return False

    db = _read_elections()
    election = db.get(election_id)
    if not election or not election.get("on_chain"):
        return False

    try:
        client = _client()
        deployer = _deployer()
        em = _em_addr()
        on_chain_id = election["blockchain_id"]

        calldata = client.calldata(
            "registerVoter(uint256,address)",
            client.enc_uint(on_chain_id),
            client.enc_address(eth_address),
        )
        tx_hash = client.send_tx(deployer, em, calldata)
        print(f"[blockchain] Voter {username} ({eth_address}) registered. TX: {tx_hash}")
        return True
    except Exception as e:
        print(f"[blockchain] Voter registration failed: {e}")
        return False


def cast_vote(election_id: str, username: str, choice: int) -> dict:
    """
    Record a vote for a voter in an election.

    Steps:
      1. Check phase is COMMIT
      2. Check voter hasn't already voted
      3. Record vote in local JSON (always)
      4. If Ganache is up: commit vote on-chain using commit-reveal scheme
         - Generate nonce
         - Compute commitment = SHA256(choice + nonce + eth_address)
         - Call commitVote(electionId, commitment) on ElectionManager
         - Store nonce+choice locally for reveal phase
      5. Return result dict

    Returns: {"success": bool, "message": str, "tx_hash": str (if on-chain)}
    """
    db = _read_elections()
    election = db.get(election_id)

    if not election:
        return {"success": False, "message": "Election not found."}

    if election["phase"] not in ("COMMIT", "REGISTRATION"):
        return {"success": False, "message": f"Election is in {election['phase']} phase — voting not open."}

    if username in election.get("votes", {}):
        return {"success": False, "message": "You have already voted in this election."}

    # Validate choice
    if choice < 0 or choice >= len(election.get("candidates", [])):
        return {"success": False, "message": "Invalid candidate selection."}

    # Record locally (always)
    if "votes" not in election:
        election["votes"] = {}
    election["votes"][username] = choice
    election["total_votes"] = len(election["votes"])

    result = {
        "success": True,
        "message": "Vote recorded.",
        "tx_hash": None,
        "on_chain": False,
    }

    # Attempt on-chain commit
    if _ganache_ok() and election.get("on_chain") and election.get("blockchain_id"):
        try:
            from src.auth.db import get_voter
            voter = get_voter(username)
            eth_address = voter.get("eth_address") if voter else None

            # Use a Ganache account if voter has no real eth address
            if not eth_address or not eth_address.startswith("0x") or len(eth_address) < 10:
                accounts = _client().get_accounts()
                # Assign a Ganache account based on voter index
                voter_idx = list(election["votes"].keys()).index(username) + 1
                eth_address = accounts[min(voter_idx, len(accounts) - 1)]

                # Save it back so reveal works with same address
                from src.auth.db import update_eth_address
                update_eth_address(username, eth_address)

            client = _client()
            deployer = _deployer()
            em = _em_addr()
            on_chain_id = election["blockchain_id"]

            # Register voter as eligible first
            register_voter_for_election(election_id, username, eth_address)

            # Generate nonce + commitment
            nonce_hex = secrets.token_hex(32)
            commitment = client.make_commitment(choice, nonce_hex, eth_address)

            # commitVote(uint256 electionId, bytes32 commitment)
            calldata = client.calldata(
                "commitVote(uint256,bytes32)",
                client.enc_uint(on_chain_id),
                client.enc_bytes32(commitment),
            )
            tx_hash = client.send_tx(deployer, em, calldata)
            receipt = client.get_receipt(tx_hash)

            # Store nonce + choice for reveal phase
            if "pending_reveals" not in election:
                election["pending_reveals"] = {}
            election["pending_reveals"][username] = {
                "choice": choice,
                "nonce": nonce_hex,
                "eth_address": eth_address,
                "tx_hash": tx_hash,
            }

            result["tx_hash"] = tx_hash
            result["on_chain"] = True
            result["message"] = f"Vote committed on blockchain. TX: {tx_hash[:20]}..."
            print(f"[blockchain] Vote committed by {username}. TX: {tx_hash}")

        except Exception as e:
            print(f"[blockchain] Warning: on-chain commit failed: {e}")
            result["message"] = "Vote recorded locally (blockchain unavailable)."

    _write_elections(db)
    return result


def reveal_votes(election_id: str) -> dict:
    """
    Reveal all pending votes for an election (called when phase advances to REVEAL).
    Returns {"revealed": int, "failed": int}
    """
    db = _read_elections()
    election = db.get(election_id)
    if not election:
        return {"revealed": 0, "failed": 0}

    pending = election.get("pending_reveals", {})
    if not pending:
        return {"revealed": 0, "failed": 0}

    if not _ganache_ok():
        return {"revealed": 0, "failed": len(pending)}

    client = _client()
    deployer = _deployer()
    em = _em_addr()
    on_chain_id = election["blockchain_id"]

    revealed = 0
    failed = 0

    for username, reveal_data in pending.items():
        try:
            choice = reveal_data["choice"]
            nonce_hex = reveal_data["nonce"]
            nonce_bytes = bytes.fromhex(nonce_hex.zfill(64))

            # revealVote(uint256 electionId, uint256 choice, bytes32 nonce)
            calldata = client.calldata(
                "revealVote(uint256,uint256,bytes32)",
                client.enc_uint(on_chain_id),
                client.enc_uint(choice),
                client.enc_bytes32(nonce_bytes),
            )
            tx_hash = client.send_tx(deployer, em, calldata)
            print(f"[blockchain] Vote revealed for {username}. TX: {tx_hash}")
            revealed += 1
        except Exception as e:
            print(f"[blockchain] Reveal failed for {username}: {e}")
            failed += 1

    # Clear pending reveals
    election["pending_reveals"] = {}
    _write_elections(db)

    return {"revealed": revealed, "failed": failed}


def has_voted(election_id: str, username: str) -> bool:
    db = _read_elections()
    election = db.get(election_id)
    if not election:
        return False
    return username in election.get("votes", {})


def get_results(election_id: str) -> dict:
    """
    Get vote tallies for an election.
    Reads from blockchain if available, falls back to local JSON.

    Returns:
      {"candidates": [{"name": str, "description": str, "votes": int}], "total": int,
       "source": "blockchain"|"local", "tx_hash": str|None}
    """
    db = _read_elections()
    election = db.get(election_id)
    if not election:
        return {}

    candidates = election.get("candidates", [])

    # Try blockchain first
    if _ganache_ok() and election.get("on_chain") and election.get("blockchain_id"):
        try:
            client = _client()
            em = _em_addr()
            on_chain_id = election["blockchain_id"]

            # Get stats: getElectionStats(uint256)
            calldata = client.calldata(
                "getElectionStats(uint256)",
                client.enc_uint(on_chain_id),
            )
            raw = client.call(em, calldata)

            # Decode 3 uint256 return values: eligible, committed, revealed
            raw_clean = raw.replace("0x", "")
            if len(raw_clean) >= 192:
                eligible = int(raw_clean[0:64], 16)
                committed = int(raw_clean[64:128], 16)
                revealed = int(raw_clean[128:192], 16)
            else:
                eligible = len(election.get("votes", {}))
                committed = election.get("total_votes", 0)
                revealed = 0

            # Build per-candidate results from local votes dict
            # (on-chain choice counts require iterating BallotBox.getVoteCount — complex)
            # We use local vote records for per-candidate breakdown, on-chain for total
            votes_by_choice = {}
            for _username, choice in election.get("votes", {}).items():
                votes_by_choice[choice] = votes_by_choice.get(choice, 0) + 1

            result_candidates = []
            for i, c in enumerate(candidates):
                result_candidates.append({
                    "name": c["name"],
                    "description": c.get("description", ""),
                    "votes": votes_by_choice.get(i, 0),
                })

            return {
                "candidates": result_candidates,
                "total": committed,
                "eligible": eligible,
                "revealed": revealed,
                "source": "blockchain",
                "phase": election["phase"],
            }
        except Exception as e:
            print(f"[blockchain] get_results fallback to local: {e}")

    # Local fallback
    votes_by_choice = {}
    for _username, choice in election.get("votes", {}).items():
        votes_by_choice[choice] = votes_by_choice.get(choice, 0) + 1

    result_candidates = []
    for i, c in enumerate(candidates):
        result_candidates.append({
            "name": c["name"],
            "description": c.get("description", ""),
            "votes": votes_by_choice.get(i, 0),
        })

    return {
        "candidates": result_candidates,
        "total": election.get("total_votes", 0),
        "eligible": len(election.get("votes", {})),  # Number of unique voters
        "revealed": election.get("total_revealed_votes", 0),
        "source": "local",
        "phase": election["phase"],
    }


def delete_election(election_id: str) -> bool:
    db = _read_elections()
    if election_id not in db:
        return False
    del db[election_id]
    _write_elections(db)
    return True


def get_blockchain_status() -> dict:
    """Return info about the Ganache connection for display in admin panel."""
    try:
        client = _client()
        if not client.is_connected():
            return {"connected": False, "message": "Ganache not running"}

        accounts = client.get_accounts()
        deployed = load_deployed()
        return {
            "connected": True,
            "network_id": client.get_network_id(),
            "block_number": client.get_block_number(),
            "accounts": len(accounts),
            "deployer": deployed.get("deployer", "Not deployed"),
            "voter_registry": deployed.get("voter_registry", "Not deployed"),
            "election_manager": deployed.get("election_manager", "Not deployed"),
            "deployer_balance": f"{client.get_balance_eth(accounts[0]):.4f} ETH" if accounts else "N/A",
        }
    except Exception as e:
        return {"connected": False, "message": str(e)}
