// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

import { IERC20 } from "forge-std/interfaces/IERC20.sol";

/// @title Receives token + ETH from dapp (via voucher) and records liquidity migration params.
/// Actual Uniswap pool creation / addLiquidity would be done by the same voucher or a follow-up
/// that pulls token from this contract and adds to a DEX. This contract holds the token and ETH
/// so the voucher can transfer here, then a separate call (or same voucher) can create pool and add liquidity.
/// For a minimal implementation we just receive and hold; frontend or another contract can add liquidity.
contract LiquidityMigrator {
    address public immutable dapp;
    /// roundId => token address
    mapping(bytes32 => address) public roundToken;
    /// roundId => ETH received for liquidity
    mapping(bytes32 => uint256) public roundEth;
    /// roundId => token amount received for liquidity
    mapping(bytes32 => uint256) public roundTokenAmount;

    event LiquidityReceived(bytes32 indexed roundId, address indexed token, uint256 tokenAmount, uint256 ethAmount);

    constructor(address dapp_) {
        require(dapp_ != address(0), "zero address");
        dapp = dapp_;
    }

    receive() external payable {}

    /// @notice Register liquidity for a round. Dapp sends token to this contract first, then calls this with the amounts.
    /// Token must be transferred to this contract before calling (e.g. vault or factory sends token here for the pool).
    function registerLiquidity(
        bytes32 roundId_,
        address token_,
        uint256 tokenAmount_
    ) external payable {
        require(msg.sender == dapp, "only dapp");
        require(token_ != address(0), "zero token");
        roundToken[roundId_] = token_;
        roundTokenAmount[roundId_] = tokenAmount_;
        roundEth[roundId_] = msg.value;
        emit LiquidityReceived(roundId_, token_, tokenAmount_, msg.value);
    }
}
