"""
Blockchain bridge: communicates with the NestJS e-voting API.
After VC-MFA authentication succeeds, this module:
  - Registers the voter on-chain
  - Submits vote commitments
  - Reveals votes
All calls include the VC auth token so the API can verify MFA was completed.
"""
import os
import requests
from typing import Optional

# URL of the NestJS e-voting API
EVOTING_API_BASE = os.getenv("EVOTING_API_URL", "http://localhost:3000")


class BlockchainBridge:
    def __init__(self, api_base: str = EVOTING_API_BASE):
        self.api_base = api_base.rstrip("/")
        self._jwt: Optional[str] = None

    # -------------------------------------------------------------------------
    # Auth
    # -------------------------------------------------------------------------
    def login(self, email: str, password: str) -> bool:
        """Login to the NestJS API and store the JWT."""
        resp = requests.post(f"{self.api_base}/auth/login", json={
            "email": email,
            "password": password,
        }, timeout=10)
        if resp.status_code == 200:
            self._jwt = resp.json().get("accessToken")
            return True
        return False

    def register(self, email: str, username: str, password: str,
                 first_name: str = "", last_name: str = "") -> dict:
        """Register a voter on the NestJS API (creates DB record)."""
        resp = requests.post(f"{self.api_base}/auth/register", json={
            "email": email,
            "username": username,
            "password": password,
            "firstName": first_name,
            "lastName": last_name,
        }, timeout=10)
        return resp.json()

    def _headers(self, vc_token: str = None) -> dict:
        h = {"Content-Type": "application/json"}
        if self._jwt:
            h["Authorization"] = f"Bearer {self._jwt}"
        if vc_token:
            # Custom header carrying the VC-MFA auth token
            h["X-VC-Auth-Token"] = vc_token
        return h

    # -------------------------------------------------------------------------
    # Elections
    # -------------------------------------------------------------------------
    def get_elections(self) -> list:
        resp = requests.get(f"{self.api_base}/elections", headers=self._headers(), timeout=10)
        return resp.json() if resp.status_code == 200 else []

    def get_election(self, election_id: str) -> dict:
        resp = requests.get(f"{self.api_base}/elections/{election_id}",
                            headers=self._headers(), timeout=10)
        return resp.json() if resp.status_code == 200 else {}

    # -------------------------------------------------------------------------
    # Voting (requires VC auth token)
    # -------------------------------------------------------------------------
    def commit_vote(self, election_id: str, choice: int, nonce: str,
                    vc_token: str) -> dict:
        """
        Commit a vote. The vc_token proves VC-MFA was completed.
        The NestJS API should verify this token before forwarding to the blockchain.
        """
        resp = requests.post(
            f"{self.api_base}/ballot/commit",
            json={"electionId": election_id, "choice": choice, "nonce": nonce},
            headers=self._headers(vc_token),
            timeout=15,
        )
        return resp.json()

    def reveal_vote(self, election_id: str, choice: int, nonce: str,
                    vc_token: str) -> dict:
        """Reveal a previously committed vote."""
        resp = requests.post(
            f"{self.api_base}/ballot/reveal",
            json={"electionId": election_id, "choice": choice, "nonce": nonce},
            headers=self._headers(vc_token),
            timeout=15,
        )
        return resp.json()

    def get_vote_status(self, election_id: str) -> dict:
        resp = requests.get(
            f"{self.api_base}/ballot/status/{election_id}",
            headers=self._headers(),
            timeout=10,
        )
        return resp.json() if resp.status_code == 200 else {}

    # -------------------------------------------------------------------------
    # Voter registration on-chain
    # -------------------------------------------------------------------------
    def register_voter_on_chain(self, election_id: str, eth_address: str,
                                vc_token: str) -> dict:
        """Register a voter's Ethereum address for an election after VC-MFA auth."""
        resp = requests.post(
            f"{self.api_base}/elections/{election_id}/voters",
            json={"ethAddress": eth_address, "isEligible": True},
            headers=self._headers(vc_token),
            timeout=15,
        )
        return resp.json()
