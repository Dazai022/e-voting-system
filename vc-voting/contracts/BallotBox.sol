// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/AccessControl.sol";
import "./interfaces/IVotingSystem.sol";
import "./VoterRegistry.sol";

/**
 * @title BallotBox
 * @dev Handles commit-reveal voting mechanism for elections
 */
contract BallotBox is AccessControl {

    bytes32 public constant ELECTION_MANAGER_ROLE = keccak256("ELECTION_MANAGER_ROLE");

    VoterRegistry public immutable voterRegistry;
    
    uint256 public immutable electionId;
    
    // voter => VoteCommitment
    mapping(address => IVotingSystem.VoteCommitment) private _commitments;
    
    // voter => VoteReveal
    mapping(address => IVotingSystem.VoteReveal) private _reveals;
    
    // choice => vote count
    mapping(uint256 => uint256) private _voteCounts;
    
    uint256 private _totalVotes;
    uint256 private _totalRevealedVotes;
    bool private _tallyComplete;

    event VoteCommitted(
        uint256 indexed electionId,
        address indexed voter,
        bytes32 commitment,
        uint256 timestamp
    );

    event VoteRevealed(
        uint256 indexed electionId,
        address indexed voter,
        uint256 choice,
        bytes32 nonce,
        uint256 timestamp
    );

    event TallyComplete(
        uint256 indexed electionId,
        uint256 totalVotes,
        uint256 totalRevealedVotes
    );

    constructor(
        uint256 _electionId,
        address _voterRegistry,
        address _electionManager
    ) {
        electionId = _electionId;
        voterRegistry = VoterRegistry(_voterRegistry);
        
        _grantRole(DEFAULT_ADMIN_ROLE, msg.sender);
        _grantRole(ELECTION_MANAGER_ROLE, _electionManager);
    }

    /**
     * @dev Commit a vote with a hash commitment
     * @param commitment The hash of the vote choice and nonce
     */
    function commitVote(bytes32 commitment) external {
        require(commitment != bytes32(0), "Invalid commitment");
        // Note: Eligibility and commitment status checks are handled by ElectionManager
        
        _commitments[msg.sender] = IVotingSystem.VoteCommitment({
            commitment: commitment,
            timestamp: block.timestamp,
            committed: true,
            revealed: false
        });
        
        _totalVotes++;
        // Note: markVoteCommitted is called by ElectionManager after this function
        
        emit VoteCommitted(electionId, msg.sender, commitment, block.timestamp);
    }

    /**
     * @dev Commit a vote on behalf of a voter (called by ElectionManager)
     * @param voter The voter address
     * @param commitment The hash of the vote choice and nonce
     */
    function commitVoteFor(address voter, bytes32 commitment) external onlyRole(ELECTION_MANAGER_ROLE) {
        require(commitment != bytes32(0), "Invalid commitment");
        require(voterRegistry.isEligible(electionId, voter), "Not eligible to vote");
        require(!voterRegistry.hasCommitted(electionId, voter), "Already committed");
        
        _commitments[voter] = IVotingSystem.VoteCommitment({
            commitment: commitment,
            timestamp: block.timestamp,
            committed: true,
            revealed: false
        });
        
        _totalVotes++;
        voterRegistry.markVoteCommitted(electionId, voter);
        
        emit VoteCommitted(electionId, voter, commitment, block.timestamp);
    }

    /**
     * @dev Reveal a vote with the original choice and nonce
     * @param choice The vote choice
     * @param nonce The nonce used in the commitment
     */
    function revealVote(uint256 choice, bytes32 nonce) external {
        // Note: Commitment and reveal status checks are handled by ElectionManager
        
        bytes32 commitment = keccak256(abi.encodePacked(choice, nonce, msg.sender));
        require(_commitments[msg.sender].commitment == commitment, "Invalid reveal");
        
        _reveals[msg.sender] = IVotingSystem.VoteReveal({
            choice: choice,
            nonce: nonce,
            timestamp: block.timestamp
        });
        
        _commitments[msg.sender].revealed = true;
        _voteCounts[choice]++;
        _totalRevealedVotes++;
        // Note: markVoteRevealed is called by ElectionManager after this function
        
        emit VoteRevealed(electionId, msg.sender, choice, nonce, block.timestamp);
    }

    /**
     * @dev Reveal a vote on behalf of a voter (called by ElectionManager)
     * @param voter The voter address
     * @param choice The vote choice
     * @param nonce The nonce used in the commitment
     */
    function revealVoteFor(address voter, uint256 choice, bytes32 nonce) external onlyRole(ELECTION_MANAGER_ROLE) {
        require(voterRegistry.hasCommitted(electionId, voter), "No vote committed");
        require(!voterRegistry.hasRevealed(electionId, voter), "Already revealed");
        
        bytes32 commitment = keccak256(abi.encodePacked(choice, nonce, voter));
        require(_commitments[voter].commitment == commitment, "Invalid reveal");
        
        _reveals[voter] = IVotingSystem.VoteReveal({
            choice: choice,
            nonce: nonce,
            timestamp: block.timestamp
        });
        
        _commitments[voter].revealed = true;
        _voteCounts[choice]++;
        _totalRevealedVotes++;
        
        voterRegistry.markVoteRevealed(electionId, voter);
        
        emit VoteRevealed(electionId, voter, choice, nonce, block.timestamp);
    }

    /**
     * @dev Complete the tally and return results
     * @return results Array of vote counts for each choice
     */
    function completeTally() external onlyRole(ELECTION_MANAGER_ROLE) returns (uint256[] memory) {
        require(!_tallyComplete, "Tally already complete");
        
        _tallyComplete = true;
        
        // Find the maximum choice value to determine array size
        uint256 maxChoice = 0;
        for (uint256 i = 0; i < 1000; i++) { // Reasonable limit
            if (_voteCounts[i] > 0) {
                maxChoice = i;
            }
        }
        
        uint256[] memory results = new uint256[](maxChoice + 1);
        for (uint256 i = 0; i <= maxChoice; i++) {
            results[i] = _voteCounts[i];
        }
        
        emit TallyComplete(electionId, _totalVotes, _totalRevealedVotes);
        
        return results;
    }

    /**
     * @dev Get commitment for a voter
     * @param voter The voter address
     * @return VoteCommitment struct
     */
    function getCommitment(address voter) external view returns (IVotingSystem.VoteCommitment memory) {
        return _commitments[voter];
    }

    /**
     * @dev Get reveal for a voter
     * @param voter The voter address
     * @return VoteReveal struct
     */
    function getReveal(address voter) external view returns (IVotingSystem.VoteReveal memory) {
        return _reveals[voter];
    }

    /**
     * @dev Get vote count for a specific choice
     * @param choice The choice to get count for
     * @return Vote count for the choice
     */
    function getVoteCount(uint256 choice) external view returns (uint256) {
        return _voteCounts[choice];
    }

    /**
     * @dev Get total votes committed
     * @return Total committed votes
     */
    function getTotalVotes() external view returns (uint256) {
        return _totalVotes;
    }

    /**
     * @dev Get total votes revealed
     * @return Total revealed votes
     */
    function getTotalRevealedVotes() external view returns (uint256) {
        return _totalRevealedVotes;
    }

    /**
     * @dev Check if tally is complete
     * @return True if tally is complete
     */
    function isTallyComplete() external view returns (bool) {
        return _tallyComplete;
    }

    /**
     * @dev Get all vote counts (for choices with votes)
     * @return choices Array of choice values
     * @return counts Array of vote counts
     */
    function getAllVoteCounts() external view returns (uint256[] memory choices, uint256[] memory counts) {
        uint256 maxChoice = 0;
        uint256 nonZeroCount = 0;
        
        // First pass: find max choice and count non-zero entries
        for (uint256 i = 0; i < 1000; i++) {
            if (_voteCounts[i] > 0) {
                maxChoice = i;
                nonZeroCount++;
            }
        }
        
        choices = new uint256[](nonZeroCount);
        counts = new uint256[](nonZeroCount);
        
        uint256 index = 0;
        for (uint256 i = 0; i <= maxChoice; i++) {
            if (_voteCounts[i] > 0) {
                choices[index] = i;
                counts[index] = _voteCounts[i];
                index++;
            }
        }
    }
}
