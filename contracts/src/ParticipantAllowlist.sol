// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

/// @title Allowlist of addresses that participated in a bonding curve round (for discounted fees).
/// Only dapp (voucher executor) can add participants. Used by a Uniswap hook or custom router.
contract ParticipantAllowlist {
    address public immutable dapp;
    /// roundId => user => allowed
    mapping(bytes32 => mapping(address => bool)) public isParticipant;
    /// roundId => list of participants (for enumeration if needed)
    mapping(bytes32 => address[]) private _participants;

    event ParticipantsSet(bytes32 indexed roundId, address[] participants);

    constructor(address dapp_) {
        require(dapp_ != address(0), "zero address");
        dapp = dapp_;
    }

    function setParticipants(bytes32 roundId_, address[] calldata participants_) external {
        require(msg.sender == dapp, "only dapp");
        for (uint256 i = 0; i < participants_.length; i++) {
            if (!isParticipant[roundId_][participants_[i]]) {
                isParticipant[roundId_][participants_[i]] = true;
                _participants[roundId_].push(participants_[i]);
            }
        }
        emit ParticipantsSet(roundId_, participants_);
    }

    function getParticipants(bytes32 roundId_) external view returns (address[] memory) {
        return _participants[roundId_];
    }
}
