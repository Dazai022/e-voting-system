#!/usr/bin/env python3
"""
deploy_contracts.py
===================
One-shot setup script. Run this once before starting the Flask app.

What it does:
  1. Checks Ganache is running
  2. Installs solc (Solidity compiler) via py-solc-x if needed
  3. Compiles VoterRegistry.sol and ElectionManager.sol
  4. Deploys both contracts to Ganache
  5. Saves contract addresses to data/deployed_contracts.json

Usage:
    python deploy_contracts.py
    python deploy_contracts.py --force    # re-deploy even if already deployed
    python deploy_contracts.py --port 8545  # use Ganache CLI port

Requirements:
    - Ganache must be running BEFORE you run this script
    - pip install py-solc-x requests
"""
import os
import sys
import json
import argparse
import subprocess

# ── paths ──────────────────────────────────────────────────────────────
ROOT = os.path.dirname(os.path.abspath(__file__))
CONTRACTS_DIR = os.path.join(ROOT, "contracts")
DATA_DIR = os.path.join(ROOT, "data")
ARTIFACTS_DIR = os.path.join(DATA_DIR, "artifacts")
DEPLOYED_FILE = os.path.join(DATA_DIR, "deployed_contracts.json")

sys.path.insert(0, ROOT)

# ── helpers ─────────────────────────────────────────────────────────────

def banner(msg):
    print(f"\n{'='*55}\n  {msg}\n{'='*55}")


def step(msg):
    print(f"\n  ▶  {msg}")


def ok(msg):
    print(f"     ✅ {msg}")


def warn(msg):
    print(f"     ⚠️  {msg}")


def err(msg):
    print(f"     ❌ {msg}")


# ── Step 1: check Ganache ───────────────────────────────────────────────

def check_ganache(url: str) -> list:
    import requests
    step(f"Checking Ganache at {url} ...")
    try:
        resp = requests.post(url, json={
            "jsonrpc": "2.0", "method": "eth_accounts", "params": [], "id": 1
        }, timeout=5)
        accounts = resp.json().get("result", [])
        ok(f"Ganache is running — {len(accounts)} accounts found")
        for i, acc in enumerate(accounts[:3]):
            print(f"       [{i}] {acc}")
        return accounts
    except Exception as e:
        err(f"Cannot reach Ganache: {e}")
        print("""
  ┌─────────────────────────────────────────────────────┐
  │  Ganache is not running. Start it first:            │
  │                                                     │
  │  Option A — Ganache GUI (recommended for beginners) │
  │    Download: https://trufflesuite.com/ganache/      │
  │    Open the app → New Workspace → Start             │
  │    Default port: 7545                               │
  │                                                     │
  │  Option B — Ganache CLI                             │
  │    npm install -g ganache                           │
  │    ganache --port 7545                              │
  └─────────────────────────────────────────────────────┘
        """)
        sys.exit(1)


# ── Step 2: install solc ────────────────────────────────────────────────

def ensure_solc():
    step("Checking Solidity compiler (solc) ...")
    try:
        import solcx
        installed = solcx.get_installed_solc_versions()
        if installed:
            ok(f"solc {installed[0]} already installed")
            solcx.set_solc_version(installed[0])
            return solcx
        raise Exception("No versions installed")
    except ImportError:
        warn("py-solc-x not installed. Installing...")
        subprocess.run([sys.executable, "-m", "pip", "install", "py-solc-x"], check=True)
        import solcx

    step("Downloading solc 0.8.20 ...")
    import solcx
    solcx.install_solc("0.8.20")
    solcx.set_solc_version("0.8.20")
    ok("solc 0.8.20 installed")
    return solcx


# ── Step 3: compile contracts ───────────────────────────────────────────

def compile_contracts(solcx) -> dict:
    step("Compiling smart contracts ...")
    os.makedirs(ARTIFACTS_DIR, exist_ok=True)

    # Read all contract source files
    sources = {}
    for fname in os.listdir(CONTRACTS_DIR):
        if fname.endswith(".sol"):
            fpath = os.path.join(CONTRACTS_DIR, fname)
            with open(fpath) as f:
                sources[fname] = {"content": f.read()}

    # Also include interface if present
    iface_dir = os.path.join(CONTRACTS_DIR, "interfaces")
    if os.path.exists(iface_dir):
        for fname in os.listdir(iface_dir):
            if fname.endswith(".sol"):
                fpath = os.path.join(iface_dir, fname)
                with open(fpath) as f:
                    sources[f"interfaces/{fname}"] = {"content": f.read()}

    try:
        compiled = solcx.compile_standard(
            {
                "language": "Solidity",
                "sources": sources,
                "settings": {
                    "optimizer": {"enabled": True, "runs": 200},
                    "outputSelection": {
                        "*": {"*": ["abi", "evm.bytecode.object"]}
                    },
                    "remappings": [
                        f"@openzeppelin/contracts/={os.path.join(ROOT, 'node_modules', '@openzeppelin', 'contracts')}/"
                    ],
                },
            },
            allow_paths=[CONTRACTS_DIR, os.path.join(ROOT, "node_modules")],
        )

        artifacts = {}
        for src_file, contracts in compiled["contracts"].items():
            for contract_name, data in contracts.items():
                bytecode = data["evm"]["bytecode"]["object"]
                abi = data["abi"]
                if not bytecode:
                    continue
                artifact = {"abi": abi, "bytecode": "0x" + bytecode}
                artifacts[contract_name] = artifact
                # Save artifact
                artifact_path = os.path.join(ARTIFACTS_DIR, f"{contract_name}.json")
                with open(artifact_path, "w") as f:
                    json.dump(artifact, f, indent=2)
                ok(f"Compiled {contract_name} → {len(bytecode)//2} bytes")

        return artifacts

    except Exception as e:
        err(f"Compilation failed: {e}")
        print("\n  Possible causes:")
        print("  • @openzeppelin/contracts not found (contracts use AccessControl)")
        print("  • Run: npm install @openzeppelin/contracts  in the project root")
        print("  • Or use Hardhat: npx hardhat compile")
        sys.exit(1)


# ── Step 4: deploy ──────────────────────────────────────────────────────

def deploy(url: str, accounts: list, artifacts: dict, force: bool) -> dict:
    import requests

    def rpc(method, params=None, rid=1):
        resp = requests.post(url, json={
            "jsonrpc": "2.0", "method": method,
            "params": params or [], "id": rid
        }, timeout=15)
        data = resp.json()
        if "error" in data:
            raise RuntimeError(data["error"].get("message", str(data["error"])))
        return data.get("result")

    def send_tx(from_addr, data_hex, to=None):
        tx = {
            "from": from_addr,
            "data": data_hex,
            "gas": hex(6_000_000),
            "gasPrice": hex(20_000_000_000),
        }
        if to:
            tx["to"] = to
        tx_hash = rpc("eth_sendTransaction", [tx])
        receipt = rpc("eth_getTransactionReceipt", [tx_hash])
        return tx_hash, receipt

    # Check if already deployed
    deployed = {}
    if os.path.exists(DEPLOYED_FILE) and not force:
        with open(DEPLOYED_FILE) as f:
            deployed = json.load(f)
        if deployed.get("voter_registry") and deployed.get("election_manager"):
            step("Contracts already deployed. Skipping (use --force to redeploy).")
            ok(f"VoterRegistry:   {deployed['voter_registry']}")
            ok(f"ElectionManager: {deployed['election_manager']}")
            return deployed

    deployer = accounts[0]
    step(f"Deploying from {deployer} ...")

    deployed = {"deployer": deployer}

    # Deploy VoterRegistry
    step("Deploying VoterRegistry ...")
    if "VoterRegistry" not in artifacts:
        err("VoterRegistry artifact not found after compilation")
        sys.exit(1)

    tx_hash, receipt = send_tx(deployer, artifacts["VoterRegistry"]["bytecode"])
    vr_addr = receipt["contractAddress"]
    deployed["voter_registry"] = vr_addr
    deployed["voter_registry_tx"] = tx_hash
    ok(f"VoterRegistry deployed → {vr_addr}")
    ok(f"TX: {tx_hash}")

    # Deploy ElectionManager (constructor needs VoterRegistry address)
    step("Deploying ElectionManager ...")
    if "ElectionManager" not in artifacts:
        err("ElectionManager artifact not found after compilation")
        sys.exit(1)

    # ABI-encode constructor arg: address (32 bytes, left-padded)
    vr_addr_encoded = vr_addr.lower().replace("0x", "").zfill(64)
    em_bytecode = artifacts["ElectionManager"]["bytecode"] + vr_addr_encoded

    tx_hash, receipt = send_tx(deployer, em_bytecode)
    em_addr = receipt["contractAddress"]
    deployed["election_manager"] = em_addr
    deployed["election_manager_tx"] = tx_hash
    ok(f"ElectionManager deployed → {em_addr}")
    ok(f"TX: {tx_hash}")

    # Network info
    deployed["network_id"] = rpc("net_version")
    deployed["block_number"] = int(rpc("eth_blockNumber"), 16)

    # Save
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(DEPLOYED_FILE, "w") as f:
        json.dump(deployed, f, indent=2)
    ok(f"Saved to {DEPLOYED_FILE}")

    return deployed


# ── Main ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deploy voting contracts to Ganache")
    parser.add_argument("--port", type=int, default=7545, help="Ganache port (default 7545)")
    parser.add_argument("--force", action="store_true", help="Redeploy even if already deployed")
    args = parser.parse_args()

    ganache_url = f"http://127.0.0.1:{args.port}"
    os.environ["GANACHE_URL"] = ganache_url

    banner("VC-MFA E-Voting — Contract Deployment")

    # 1. Check Ganache
    accounts = check_ganache(ganache_url)

    # 2. Install solc
    solcx = ensure_solc()

    # 3. Compile
    artifacts = compile_contracts(solcx)

    # 4. Deploy
    result = deploy(ganache_url, accounts, artifacts, args.force)

    banner("Deployment Complete!")
    print(f"  VoterRegistry:    {result['voter_registry']}")
    print(f"  ElectionManager:  {result['election_manager']}")
    print(f"  Network ID:       {result['network_id']}")
    print(f"\n  Now start the app:  python app.py\n")
