"""
Voter enrollment: generates VC shares and registers the voter.
Share 1 stays on the server. Share 2 goes to the voter.
"""
import os
import sys
import secrets
import hashlib
import io
import base64

src_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, src_root)

from src.core.drbg import ExDRBG
from src.crypto.vc import VisualCrypto
from src.auth.db import save_voter, get_voter
from src.auth.utils import generate_secret_image

UPLOAD_DIR = os.path.join(src_root, "data", "shares")


def pil_to_base64(img) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def pil_to_hash(img) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return hashlib.sha256(buf.getvalue()).hexdigest()


def enroll_voter(username: str, password: str, eth_address: str = None, is_admin: bool = False):
    """
    Enroll a new voter or admin:
    1. Generate a secret image (OTP-like)
    2. Split into two VC shares using Ex-DRBG
    3. Store Share 1 server-side
    4. Return Share 2 (base64) to user for download
    5. Optionally link an Ethereum address for on-chain voting
    6. Set admin role if is_admin=True

    Returns dict with share2_b64, secret_code, or raises ValueError.
    """
    if get_voter(username):
        raise ValueError(f"Voter '{username}' already enrolled.")

    os.makedirs(UPLOAD_DIR, exist_ok=True)

    # Generate secret image (4-digit code)
    secret_img, secret_code = generate_secret_image()

    # Initialize DRBG + VC
    seed = secrets.randbits(256)
    drbg = ExDRBG(n=1024, m=256, d=8, seed=seed)
    vc = VisualCrypto(drbg)

    share1, share2 = vc.generate_shares(secret_img)

    # Persist Share 1 (server-side)
    s1_path = os.path.join(UPLOAD_DIR, f"{username}_s1.png")
    share1.save(s1_path)

    # Hash of Share 2 for tamper detection
    s2_hash = pil_to_hash(share2)

    # Save voter record with appropriate role
    roles = ['ADMIN'] if is_admin else ['VOTER']
    save_voter(
        username=username,
        password=password,
        seed=seed,
        s1_path=s1_path,
        eth_address=eth_address,
        vc_share2_hash=s2_hash,
        roles=roles,
    )

    return {
        "share2_b64": pil_to_base64(share2),
        "secret_code": secret_code,
        "username": username,
    }
