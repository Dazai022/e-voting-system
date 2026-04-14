// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/AccessControl.sol";

/**
 * @title VoterRegistry
 * @dev Manages voter eligibility and vote status for elections
 */
contract VoterRegistry is AccessControl {

    bytes32 public constant REGISTRAR_ROLE = keccak256("REGISTRAR_ROLE");
    bytes32 public constant ELECTION_MANAGER_ROLE = keccak256("ELECTION_MANAGER_ROLE");

    struct VoterStatus {
        bool isEligible;
        bool hasCommitted;
        bool hasRevealed;
        uint256 commitTimestamp;
        uint256 revealTimestamp;
    }

    // electionId => voter => VoterStatus
    mapping(uint256 => mapping(address => VoterStatus)) private _voterStatus;
    
    // electionId => eligible voters count
    mapping(uint256 => uint256) private _eligibleVoterCount;
    
    // electionId => committed voters count
    mapping(uint256 => uint256) private _committedVoterCount;
    
    // electionId => revealed voters count
    mapping(uint256 => uint256) private _revealedVoterCount;

    event VoterRegistered(
        uint256 indexed electionId,
        address indexed voter,
        bool eligible
    );

    event VoteCommitted(
        uint256 indexed electionId,
        address indexed voter,
        uint256 timestamp
    );

    event VoteRevealed(
        uint256 indexed electionId,
        address indexed voter,
        uint256 timestamp
    );

    constructor() {
        _grantRole(DEFAULT_ADMIN_ROLE, msg.sender);
        _grantRole(REGISTRAR_ROLE, msg.sender);
        _grantRole(ELECTION_MANAGER_ROLE, msg.sender);
    }

    /**
     * @dev Register a voter for an election
     * @param electionId The election ID
     * @param voter The voter address
     * @param eligible Whether the voter is eligible
     */
    function registerVoter(
        uint256 electionId,
        address voter,
        bool eligible
    ) public onlyRole(REGISTRAR_ROLE) {
        require(voter != address(0), "Invalid voter address");
        
        VoterStatus storage status = _voterStatus[electionId][voter];
        
        // Update eligible count
        if (status.isEligible && !eligible) {
            _eligibleVoterCount[electionId]--;
        } else if (!status.isEligible && eligible) {
            _eligibleVoterCount[electionId]++;
        }
        
        status.isEligible = eligible;
        
        emit VoterRegistered(electionId, voter, eligible);
    }

    /**
     * @dev Mark a voter as having committed their vote
     * @param electionId The election ID
     * @param voter The voter address
     */
    function markVoteCommitted(
        uint256 electionId,
        address voter
    ) external onlyRole(ELECTION_MANAGER_ROLE) {
        require(_voterStatus[electionId][voter].isEligible, "Voter not eligible");
        require(!_voterStatus[electionId][voter].hasCommitted, "Vote already committed");
        
        VoterStatus storage status = _voterStatus[electionId][voter];
        status.hasCommitted = true;
        status.commitTimestamp = block.timestamp;
        _committedVoterCount[electionId]++;
        
        emit VoteCommitted(electionId, voter, block.timestamp);
    }

    /**
     * @dev Mark a voter as having revealed their vote
     * @param electionId The election ID
     * @param voter The voter address
     */
    function markVoteRevealed(
        uint256 electionId,
        address voter
    ) external onlyRole(ELECTION_MANAGER_ROLE) {
        require(_voterStatus[electionId][voter].hasCommitted, "Vote not committed");
        require(!_voterStatus[electionId][voter].hasRevealed, "Vote already revealed");
        
        VoterStatus storage status = _voterStatus[electionId][voter];
        status.hasRevealed = true;
        status.revealTimestamp = block.timestamp;
        _revealedVoterCount[electionId]++;
        
        emit VoteRevealed(electionId, voter, block.timestamp);
    }

    /**
     * @dev Check if a voter is eligible for an election
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if eligible
     */
    function isEligible(
        uint256 electionId,
        address voter
    ) external view returns (bool) {
        return _voterStatus[electionId][voter].isEligible;
    }

    /**
     * @dev Check if a voter has committed their vote
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if committed
     */
    function hasCommitted(
        uint256 electionId,
        address voter
    ) external view returns (bool) {
        return _voterStatus[electionId][voter].hasCommitted;
    }

    /**
     * @dev Check if a voter has revealed their vote
     * @param electionId The election ID
     * @param voter The voter address
     * @return True if revealed
     */
    function hasRevealed(
        uint256 electionId,
        address voter
    ) external view returns (bool) {
        return _voterStatus[electionId][voter].hasRevealed;
    }

    /**
     * @dev Get voter status for an election
     * @param electionId The election ID
     * @param voter The voter address
     * @return VoterStatus struct
     */
    function getVoterStatus(
        uint256 electionId,
        address voter
    ) external view returns (VoterStatus memory) {
        return _voterStatus[electionId][voter];
    }

    /**
     * @dev Get eligible voter count for an election
     * @param electionId The election ID
     * @return Count of eligible voters
     */
    function getEligibleVoterCount(uint256 electionId) external view returns (uint256) {
        return _eligibleVoterCount[electionId];
    }

    /**
     * @dev Get committed voter count for an election
     * @param electionId The election ID
     * @return Count of committed voters
     */
    function getCommittedVoterCount(uint256 electionId) external view returns (uint256) {
        return _committedVoterCount[electionId];
    }

    /**
     * @dev Get revealed voter count for an election
     * @param electionId The election ID
     * @return Count of revealed voters
     */
    function getRevealedVoterCount(uint256 electionId) external view returns (uint256) {
        return _revealedVoterCount[electionId];
    }

    /**
     * @dev Batch register voters for an election
     * @param electionId The election ID
     * @param voters Array of voter addresses
     * @param eligibilities Array of eligibility statuses
     */
    function batchRegisterVoters(
        uint256 electionId,
        address[] calldata voters,
        bool[] calldata eligibilities
    ) external onlyRole(REGISTRAR_ROLE) {
        require(voters.length == eligibilities.length, "Arrays length mismatch");
        
        for (uint256 i = 0; i < voters.length; i++) {
            registerVoter(electionId, voters[i], eligibilities[i]);
        }
    }
}
