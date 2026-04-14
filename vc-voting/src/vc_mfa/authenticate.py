"""
Voter authentication via Visual Cryptography MFA.
The voter must supply their password + Share 2 image to authenticate.
On success, returns an auth token that gates the blockchain vote.
"""
import os
import sys
import secrets
import hashlib
import io
import base64

src_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, src_root)

from PIL import Image
from src.crypto.vc import VisualCrypto
from src.auth.db import get_voter, verify_password

# In-memory token store (replace with Redis/DB in production)
_active_tokens: dict = {}


def pil_to_base64(img) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def authenticate_voter(username: str, password: str, share2_file) -> dict:
    """
    Authenticate a voter using password + VC Share 2.

    Args:
        username: voter's username
        password: voter's password
        share2_file: file-like object or path to the voter's Share 2 PNG

    Returns:
        dict with:
          - success (bool)
          - auth_token (str, if success)
          - reconstruction_b64 (str, the reconstructed image for visual confirmation)
          - eth_address (str, for blockchain interaction)
          - message (str)
    """
    voter = get_voter(username)
    if not voter:
        return {"success": False, "message": "Voter not found."}

    if not verify_password(voter["password_hash"], password):
        return {"success": False, "message": "Incorrect password."}

    # Load Share 1 (server-side)
    try:
        s1 = Image.open(voter["s1_path"])
    except FileNotFoundError:
        return {"success": False, "message": "Server share missing. Contact admin."}

    # Load Share 2 (voter-supplied)
    try:
        if isinstance(share2_file, str):
            s2 = Image.open(share2_file)
        else:
            s2 = Image.open(share2_file)
    except Exception:
        return {"success": False, "message": "Could not read your Share 2 file."}

    # Dimension check
    if s1.size != s2.size:
        return {"success": False, "message": "Share dimensions mismatch - wrong file?"}

    # ── SHA-256 HASH VERIFICATION ──────────────────────────────
    # Compute hash of uploaded Share 2 and compare against stored hash.
    # This is the critical MFA check: only the exact share generated
    # during enrollment will match.
    stored_hash = voter.get("vc_share2_hash")
    if stored_hash:
        upload_buf = io.BytesIO()
        s2.save(upload_buf, format="PNG")
        upload_hash = hashlib.sha256(upload_buf.getvalue()).hexdigest()
        if upload_hash != stored_hash:
            return {
                "success": False,
                "message": "Share 2 verification failed — this is not your registered share file.",
            }
    # ───────────────────────────────────────────────────────────

    # Reconstruct secret image
    reconstruction = VisualCrypto.overlay(s1, s2)
    recon_b64 = pil_to_base64(reconstruction)

    # Issue a one-time auth token (scoped to this voter)
    token = secrets.token_hex(32)
    _active_tokens[token] = {
        "username": username,
        "eth_address": voter.get("eth_address"),
        "used": False,
    }

    return {
        "success": True,
        "auth_token": token,
        "reconstruction_b64": recon_b64,
        "eth_address": voter.get("eth_address"),
        "message": "Visual cryptography authentication successful.",
    }


def validate_token(token: str) -> dict:
    """
    Validate an auth token before allowing a vote to be cast.
    Marks the token as used (one-time use).
    """
    entry = _active_tokens.get(token)
    if not entry:
        return {"valid": False, "message": "Invalid or expired token."}
    if entry["used"]:
        return {"valid": False, "message": "Token already used."}

    entry["used"] = True
    return {
        "valid": True,
        "username": entry["username"],
        "eth_address": entry["eth_address"],
    }


def revoke_token(token: str):
    _active_tokens.pop(token, None)
