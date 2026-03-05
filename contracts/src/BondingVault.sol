// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

import { IERC20 } from "forge-std/interfaces/IERC20.sol";

/// @title Vault that holds token allocations from bonding curve rounds; participants claim their share.
/// Only the dapp (voucher executor) can set round allocations.
contract BondingVault {
    address public immutable dapp;

    /// roundId => token => user => claimable amount
    mapping(bytes32 => mapping(address => mapping(address => uint256))) public allocations;
    /// roundId => token address (so we know which token a round uses)
    mapping(bytes32 => address) public roundToken;

    event RoundSet(bytes32 indexed roundId, address indexed token, address[] participants);
    event Claimed(bytes32 indexed roundId, address indexed token, address indexed user, uint256 amount);

    constructor(address dapp_) {
        require(dapp_ != address(0), "zero address");
        dapp = dapp_;
    }

    /// @notice Set allocations for a round. Only dapp (voucher) can call. Token must have been sent to this vault.
    function setRound(
        bytes32 roundId_,
        address token_,
        address[] calldata participants_,
        uint256[] calldata amounts_
    ) external {
        require(msg.sender == dapp, "only dapp");
        require(token_ != address(0), "zero token");
        require(participants_.length == amounts_.length, "length");
        roundToken[roundId_] = token_;
        for (uint256 i = 0; i < participants_.length; i++) {
            allocations[roundId_][token_][participants_[i]] = amounts_[i];
        }
        emit RoundSet(roundId_, token_, participants_);
    }

    /// @notice Claim tokens for a round. User must have allocation.
    function claim(bytes32 roundId_) external {
        address token = roundToken[roundId_];
        require(token != address(0), "round not set");
        uint256 amount = allocations[roundId_][token][msg.sender];
        require(amount > 0, "nothing to claim");
        allocations[roundId_][token][msg.sender] = 0;
        require(IERC20(token).transfer(msg.sender, amount), "transfer failed");
        emit Claimed(roundId_, token, msg.sender, amount);
    }

    /// @notice View claimable amount for a user in a round.
    function claimable(bytes32 roundId_, address user_) external view returns (uint256) {
        address token = roundToken[roundId_];
        return token == address(0) ? 0 : allocations[roundId_][token][user_];
    }
}
