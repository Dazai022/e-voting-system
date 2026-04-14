// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title IVotingSystem
 * @dev Interface for voting system contracts
 */
interface IVotingSystem {
    
    enum ElectionPhase {
        Registration,
        Commit,
        Reveal,
        Tally,
        Complete
    }
    struct VoteCommitment {
        bytes32 commitment;  // Hash of vote + nonce
        uint256 timestamp;
        bool committed;
        bool revealed;
    }

    struct VoteReveal {
        uint256 choice;
        bytes32 nonce;
        uint256 timestamp;
    }

    struct Election {
        uint256 electionId;
        string name;
        string description;
        uint256 startTime;
        uint256 commitEndTime;
        uint256 revealEndTime;
        uint256 tallyEndTime;
        ElectionPhase currentPhase;
        address ballotBox;
        bool isActive;
        uint256 totalVotes;
        uint256 totalRevealedVotes;
    }
}
