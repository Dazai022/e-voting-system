// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/AccessControl.sol";
import "./interfaces/IVotingSystem.sol";
import "./VoterRegistry.sol";
import "./BallotBox.sol";

/**
 * @title ElectionManager
 * @dev Manages election metadata, phases, and coordinates the voting system
 */
contract ElectionManager is AccessControl, IVotingSystem {
    bytes32 public constant ELECTION_CREATOR_ROLE = keccak256("ELECTION_CREATOR_ROLE");
    bytes32 public constant PHASE_MANAGER_ROLE = keccak256("PHASE_MANAGER_ROLE");

    VoterRegistry public immutable voterRegistry;
    
    // Events
    event ElectionCreated(
        uint256 indexed electionId,
        string name,
        string description,
        uint256 startTime,
        uint256 commitEndTime,
        uint256 revealEndTime,
        address indexed creator
    );
    
    event PhaseAdvanced(
        uint256 indexed electionId,
        ElectionPhase previousPhase,
        ElectionPhase newPhase
    );
    
    uint256 private _electionCounter;
    
    // electionId => Election
    mapping(uint256 => Election) private _elections;
    
    // electionId => BallotBox
    mapping(uint256 => BallotBox) private _ballotBoxes;
    
    // electionId => election results (stored after tally)
    mapping(uint256 => uint256[]) private _electionResults;

    constructor(address _voterRegistry) {
        voterRegistry = VoterRegistry(_voterRegistry);
        
        _grantRole(DEFAULT_ADMIN_ROLE, msg.sender);
        _grantRole(ELECTION_CREATOR_ROLE, msg.sender);
        _grantRole(PHASE_MANAGER_ROLE, msg.sender);
    }

    /**
     * @dev Create a new election
     * @param name Election name
     * @param description Election description
     * @param commitDuration Duration of commit phase in seconds
     * @param revealDuration Duration of reveal phase in seconds
     * @return electionId The ID of the created election
     */
    function createElection(
        string memory name,
        string memory description,
        uint256 commitDuration,
        uint256 revealDuration
    ) external onlyRole(ELECTION_CREATOR_ROLE) returns (uint256) {
        require(bytes(name).length > 0, "Name cannot be empty");
        require(commitDuration > 0, "Commit duration must be positive");
        require(revealDuration > 0, "Reveal duration must be positive");
        
        _electionCounter++;
        uint256 electionId = _electionCounter;
        
        uint256 startTime = block.timestamp;
        uint256 commitEndTime = startTime + commitDuration;
        uint256 revealEndTime = commitEndTime + revealDuration;
        uint256 tallyEndTime = revealEndTime + 1 days; // 1 day for tally
        
        // Deploy BallotBox for this election
        BallotBox ballotBox = new BallotBox(
            electionId,
            address(voterRegistry),
            address(this)
        );
        
        _elections[electionId] = Election({
            electionId: electionId,
            name: name,
            description: description,
            startTime: startTime,
            commitEndTime: commitEndTime,
            revealEndTime: revealEndTime,
            tallyEndTime: tallyEndTime,
            currentPhase: ElectionPhase.Registration,
            ballotBox: address(ballotBox),
            isActive: true,
            totalVotes: 0,
            totalRevealedVotes: 0
        });
        
        _ballotBoxes[electionId] = ballotBox;
        
        emit ElectionCreated(
            electionId,
            name,
            description,
            startTime,
            commitEndTime,
            revealEndTime,
            address(ballotBox)
        );
        
        return electionId;
    }

    /**
     * @dev Advance the phase of an election
     * @param electionId The election ID
     */
    function advancePhase(uint256 electionId) external onlyRole(PHASE_MANAGER_ROLE) {
        Election storage election = _elections[electionId];
        require(election.isActive, "Election not active");
        
        ElectionPhase currentPhase = election.currentPhase;
        ElectionPhase newPhase = currentPhase;
        
        if (currentPhase == ElectionPhase.Registration) {
            newPhase = ElectionPhase.Commit;
        } else if (currentPhase == ElectionPhase.Commit) {
            require(block.timestamp >= election.commitEndTime, "Commit phase not ended");
            newPhase = ElectionPhase.Reveal;
        } else if (currentPhase == ElectionPhase.Reveal) {
            require(block.timestamp >= election.revealEndTime, "Reveal phase not ended");
            newPhase = ElectionPhase.Tally;
        } else if (currentPhase == ElectionPhase.Tally) {
            require(block.timestamp >= election.tallyEndTime, "Tally phase not ended");
            newPhase = ElectionPhase.Complete;
            election.isActive = false;
        } else {
            revert("Election already complete");
        }
        
        election.currentPhase = newPhase;
        
        emit PhaseAdvanced(electionId, currentPhase, newPhase);
    }

    /**
     * @dev Commit a vote for an election
     * @param electionId The election ID
     * @param commitment The vote commitment hash
     */
    function commitVote(uint256 electionId, bytes32 commitment) external {
        Election storage election = _elections[electionId];
        require(election.isActive, "Election not active");
        require(election.currentPhase == ElectionPhase.Commit, "Not in commit phase");
        require(block.timestamp <= election.commitEndTime, "Commit phase ended");
        require(voterRegistry.isEligible(electionId, msg.sender), "Not eligible to vote");
        require(!voterRegistry.hasCommitted(electionId, msg.sender), "Already committed");
        
        _ballotBoxes[electionId].commitVote(commitment);
        voterRegistry.markVoteCommitted(electionId, msg.sender);
        election.totalVotes++;
    }

    /**
     * @dev Reveal a vote for an election
     * @param electionId The election ID
     * @param choice The vote choice
     * @param nonce The nonce used in commitment
     */
    function revealVote(uint256 electionId, uint256 choice, bytes32 nonce) external {
        Election storage election = _elections[electionId];
        require(election.isActive, "Election not active");
        require(election.currentPhase == ElectionPhase.Reveal, "Not in reveal phase");
        require(block.timestamp <= election.revealEndTime, "Reveal phase ended");
        require(voterRegistry.hasCommitted(electionId, msg.sender), "No vote committed");
        require(!voterRegistry.hasRevealed(electionId, msg.sender), "Already revealed");
        
        _ballotBoxes[electionId].revealVote(choice, nonce);
        voterRegistry.markVoteRevealed(electionId, msg.sender);
        election.totalRevealedVotes++;
    }

    /**
     * @dev Tally votes for an election
     * @param electionId The election ID
     * @return results Array of vote counts for each choice
     */
    function tallyVotes(uint256 electionId) external onlyRole(PHASE_MANAGER_ROLE) returns (uint256[] memory) {
        Election storage election = _elections[electionId];
        require(election.currentPhase == ElectionPhase.Tally, "Not in tally phase");
        
        uint256[] memory results = _ballotBoxes[electionId].completeTally();
        _electionResults[electionId] = results;
        
        return results;
    }

    /**
     * @dev Register a voter for an election
     * @param electionId The election ID
     * @param voter The voter address
     */
    function registerVoter(uint256 electionId, address voter) external onlyRole(ELECTION_CREATOR_ROLE) {
        require(_elections[electionId].electionId != 0, "Election does not exist");
        voterRegistry.registerVoter(electionId, voter, true);
    }

    /**
     * @dev Check if a voter is eligible for an election
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if eligible
     */
    function isEligible(uint256 electionId, address voter) external view returns (bool) {
        return voterRegistry.isEligible(electionId, voter);
    }

    /**
     * @dev Check if a voter has committed their vote
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if committed
     */
    function hasCommitted(uint256 electionId, address voter) external view returns (bool) {
        return voterRegistry.hasCommitted(electionId, voter);
    }

    /**
     * @dev Check if a voter has revealed their vote
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if revealed
     */
    function hasRevealed(uint256 electionId, address voter) external view returns (bool) {
        return voterRegistry.hasRevealed(electionId, voter);
    }

    /**
     * @dev Get election details
     * @param electionId The election ID
     * @return Election struct
     */
    function getElection(uint256 electionId) external view returns (Election memory) {
        return _elections[electionId];
    }

    /**
     * @dev Get current phase of an election
     * @param electionId The election ID
     * @return Current election phase
     */
    function getCurrentPhase(uint256 electionId) external view returns (ElectionPhase) {
        return _elections[electionId].currentPhase;
    }

    /**
     * @dev Get ballot box for an election
     * @param electionId The election ID
     * @return BallotBox address
     */
    function getBallotBox(uint256 electionId) external view returns (address) {
        return _elections[electionId].ballotBox;
    }

    /**
     * @dev Get total number of elections
     * @return Total election count
     */
    function getElectionCount() external view returns (uint256) {
        return _electionCounter;
    }

    /**
     * @dev Batch register voters for an election
     * @param electionId The election ID
     * @param voters Array of voter addresses
     */
    function batchRegisterVoters(uint256 electionId, address[] calldata voters) external onlyRole(ELECTION_CREATOR_ROLE) {
        require(_elections[electionId].electionId != 0, "Election does not exist");
        
        bool[] memory eligibilities = new bool[](voters.length);
        for (uint256 i = 0; i < voters.length; i++) {
            eligibilities[i] = true;
        }
        
        voterRegistry.batchRegisterVoters(electionId, voters, eligibilities);
    }

    /**
     * @dev Get election statistics
     * @param electionId The election ID
     * @return eligibleCount Number of eligible voters
     * @return committedCount Number of committed votes
     * @return revealedCount Number of revealed votes
     */
    function getElectionStats(uint256 electionId) external view returns (
        uint256 eligibleCount,
        uint256 committedCount,
        uint256 revealedCount
    ) {
        eligibleCount = voterRegistry.getEligibleVoterCount(electionId);
        committedCount = voterRegistry.getCommittedVoterCount(electionId);
        revealedCount = voterRegistry.getRevealedVoterCount(electionId);
    }

    /**
     * @dev Get election results
     * @param electionId The election ID
     * @return results Array of vote counts for each choice
     */
    function getElectionResults(uint256 electionId) external view returns (uint256[] memory) {
        return _electionResults[electionId];
    }
}
