import sys
import os

src_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, src_root)

from src.blockchain.ganache_client import GanacheClient
from src.auth.elections_db import create_election, get_election, cast_vote, advance_phase, get_results, reveal_votes
from src.blockchain.deploy import load_deployed

def run_tests():
    print("=" * 60)
    print("🚀 VC-MFA BLOCKCHAIN INTEGRATION TEST")
    print("=" * 60)

    # 1. Test Ganache Connection
    print("\n[1] Testing Ganache Local Blockchain Connection...")
    client = GanacheClient()
    if not client.is_connected():
        print("❌ ERROR: Ganache is not running! Please start Ganache on port 7545.")
        return
    
    print("✅ Ganache is connected!")
    print(f"Network ID: {client.get_network_id()}")
    print(f"Block Number: {client.get_block_number()}")
    
    accounts = client.get_accounts()
    print(f"Available Accounts: {len(accounts)}")
    
    # 2. Check Deployed Contracts
    print("\n[2] Checking Deployed Contracts...")
    deployed = load_deployed()
    
    if not deployed:
        print("❌ ERROR: Contracts not deployed! Run deploy.py first.")
        return
        
    print(f"✅ VoterRegistry Contract: {deployed.get('voter_registry')}")
    print(f"✅ ElectionManager Contract: {deployed.get('election_manager')}")
    
    # 3. Create a Test Election
    print("\n[3] Creating Test Election on Blockchain...")
    candidates = [{"name": "Alice"}, {"name": "Bob"}]
    
    # commit_duration and reveal_duration artificially set to 5 minutes so it's long enough
    election = create_election(
        name="Automated Test Election",
        description="E2E test for Ganache Blockchain",
        candidates=candidates,
        commit_duration=300, 
        reveal_duration=300
    )
    
    eid = election['id']
    
    if not election['on_chain']:
        print("❌ ERROR: Election was not created on the blockchain. Check Ganache logs.")
        return
        
    print(f"✅ Election Created Successfully!")
    print(f"Local ID: {eid}")
    print(f"Blockchain ID: {election['blockchain_id']}")
    print(f"Transaction Hash: {election['tx_hash']}")
    print(f"Ballot Box Address: {election.get('ballot_box')}")
    print(f"Phase: {election['phase']}")

    # Advance to COMMIT phase
    print("\n[4] Advancing to COMMIT Phase...")
    new_phase = advance_phase(eid)
    print(f"✅ Advanced to: {new_phase}")

    # 4. Cast a Vote
    print("\n[5] Casting a test vote for Alice (Candidate 0)...")
    vote_result = cast_vote(eid, "test_voter_1", 0)
    
    if not vote_result['success']:
        print(f"❌ ERROR: Vote Failed - {vote_result['message']}")
        return
        
    print(f"✅ Vote Committed Successfully!")
    print(f"Transaction Hash: {vote_result['tx_hash']}")
    
    # Advance to REVEAL Phase
    print("\n[6] Advancing to REVEAL Phase...")
    new_phase = advance_phase(eid)
    print(f"✅ Advanced to: {new_phase}")
    
    # 5. Reveal Vote
    print("\n[7] Revealing the committed vote...")
    reveal_res = reveal_votes(eid)
    print(f"✅ Votes Revealed: {reveal_res['revealed']}")
    
    # Advance to TALLY and then COMPLETE Phase
    print("\n[8] Advancing to TALLY and COMPLETE Phases...")
    advance_phase(eid) # Tally
    advance_phase(eid) # Complete
    
    # 6. Fetch Results
    print("\n[9] Fetching Final Results from Blockchain...")
    results = get_results(eid)
    
    print("\n📊 FINAL ELECTION TALLY:")
    for c in results['candidates']:
        print(f"- {c['name']}: {c['votes']} votes")
        
    if results['candidates'][0]['votes'] == 1:
        print("\n🎉 ALL TESTS PASSED! Blockchain Integration works perfectly!")
    else:
        print("\n❌ TEST FAILED: Alice did not get the vote in the final tally.")

if __name__ == "__main__":
    run_tests()
