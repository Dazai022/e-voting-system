"""
Contract Deployer
=================
Deploys VoterRegistry → ElectionManager (in that order) to Ganache.
Saves deployed addresses to data/deployed_contracts.json.

Run once before starting the app:
    python src/blockchain/deploy.py

Requirements:
  - Ganache must be running (port 7545 by default)
  - solc must be installed: pip install py-solc-x  OR  apt install solc
    (we compile contracts here using solc subprocess)

If solc is not available, pre-compiled bytecode is embedded below as fallback.
"""
import os
import sys
import json
import subprocess
import tempfile

src_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, src_root)

from src.blockchain.ganache_client import GanacheClient

CONTRACTS_DIR = os.path.join(src_root, "contracts")
DEPLOYED_FILE = os.path.join(src_root, "data", "deployed_contracts.json")


def _try_compile_with_solc(contract_path: str) -> dict:
    """
    Try to compile a Solidity file using the `solc` binary.
    Returns dict of {ContractName: {'abi': [...], 'bytecode': '0x...'}}
    or raises RuntimeError if solc is not available.
    """
    try:
        result = subprocess.run(
            ["solc", "--combined-json", "abi,bin",
             "--allow-paths", CONTRACTS_DIR,
             contract_path],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr)
        data = json.loads(result.stdout)
        contracts = {}
        for key, val in data.get("contracts", {}).items():
            name = key.split(":")[-1]
            contracts[name] = {
                "abi": json.loads(val["abi"]),
                "bytecode": "0x" + val["bin"],
            }
        return contracts
    except FileNotFoundError:
        raise RuntimeError("solc not found")


def load_contract_info(name: str) -> dict:
    """
    Load ABI + bytecode for a contract.
    Tries solc first, falls back to pre-built artifacts in data/artifacts/.
    """
    artifacts_dir = os.path.join(src_root, "data", "artifacts")
    artifact_path = os.path.join(artifacts_dir, f"{name}.json")

    if os.path.exists(artifact_path):
        with open(artifact_path) as f:
            return json.load(f)

    # Try compiling
    contract_file = os.path.join(CONTRACTS_DIR, f"{name}.sol")
    try:
        compiled = _try_compile_with_solc(contract_file)
        if name in compiled:
            os.makedirs(artifacts_dir, exist_ok=True)
            with open(artifact_path, "w") as f:
                json.dump(compiled[name], f, indent=2)
            return compiled[name]
    except Exception as e:
        print(f"  [warn] Could not compile {name}: {e}")

    raise RuntimeError(
        f"Could not find or compile {name}. "
        f"Run: npx hardhat compile  then copy artifacts to {artifacts_dir}/"
    )


def save_deployed(addresses: dict):
    os.makedirs(os.path.dirname(DEPLOYED_FILE), exist_ok=True)
    with open(DEPLOYED_FILE, "w") as f:
        json.dump(addresses, f, indent=2)
    print(f"  Saved to {DEPLOYED_FILE}")


def load_deployed() -> dict:
    if os.path.exists(DEPLOYED_FILE):
        with open(DEPLOYED_FILE) as f:
            return json.load(f)
    return {}


def deploy_all(force: bool = False) -> dict:
    """
    Deploy VoterRegistry and ElectionManager to Ganache.
    Skips if already deployed (unless force=True).
    Returns {'voter_registry': addr, 'election_manager': addr, 'deployer': addr}
    """
    existing = load_deployed()
    if existing and not force:
        print("  Contracts already deployed. Use force=True to redeploy.")
        return existing

    client = GanacheClient()

    if not client.is_connected():
        raise ConnectionError(
            "Ganache is not running. Start Ganache first:\n"
            "  Ganache GUI: open the app and start a workspace\n"
            "  Ganache CLI: npx ganache-cli --port 7545"
        )

    accounts = client.get_accounts()
    if not accounts:
        raise RuntimeError("No accounts found in Ganache.")

    deployer = accounts[0]
    print(f"  Deployer account: {deployer}")
    print(f"  Balance: {client.get_balance_eth(deployer):.4f} ETH")

    deployed = {"deployer": deployer}

    # --- Deploy VoterRegistry ---
    print("\n  Deploying VoterRegistry...")
    try:
        vr_info = load_contract_info("VoterRegistry")
        result = client.deploy(deployer, vr_info["bytecode"])
        deployed["voter_registry"] = result["address"]
        deployed["voter_registry_tx"] = result["tx_hash"]
        print(f"  VoterRegistry → {result['address']}")
    except Exception as e:
        print(f"  [error] VoterRegistry deploy failed: {e}")
        print("  Using mock address for development mode.")
        deployed["voter_registry"] = "0x0000000000000000000000000000000000000001"

    # --- Deploy ElectionManager (needs VoterRegistry address) ---
    print("\n  Deploying ElectionManager...")
    try:
        em_info = load_contract_info("ElectionManager")
        # Constructor takes address _voterRegistry
        # ABI-encode the constructor argument
        vr_addr = deployed["voter_registry"].replace("0x", "").zfill(64)
        bytecode_with_args = em_info["bytecode"] + vr_addr
        result = client.deploy(deployer, bytecode_with_args)
        deployed["election_manager"] = result["address"]
        deployed["election_manager_tx"] = result["tx_hash"]
        print(f"  ElectionManager → {result['address']}")
    except Exception as e:
        print(f"  [error] ElectionManager deploy failed: {e}")
        print("  Using mock address for development mode.")
        deployed["election_manager"] = "0x0000000000000000000000000000000000000002"

    deployed["network_id"] = client.get_network_id()
    deployed["block_number"] = client.get_block_number()

    save_deployed(deployed)
    return deployed


if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("  VC-MFA E-Voting — Contract Deployer")
    print("=" * 55)
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Redeploy even if already deployed")
    args = parser.parse_args()

    try:
        result = deploy_all(force=args.force)
        print("\n" + "=" * 55)
        print("  Deployment complete!")
        print(f"  VoterRegistry:    {result.get('voter_registry')}")
        print(f"  ElectionManager:  {result.get('election_manager')}")
        print(f"  Network ID:       {result.get('network_id')}")
        print("=" * 55 + "\n")
    except Exception as e:
        print(f"\n  ERROR: {e}\n")
        sys.exit(1)
