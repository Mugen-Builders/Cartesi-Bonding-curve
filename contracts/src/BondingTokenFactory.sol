// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

import { BondingToken } from "./BondingToken.sol";
import { BondingVault } from "./BondingVault.sol";

/// @title Factory that creates ERC20 tokens and mints total supply to the BondingVault, then sets round allocations.
/// Only the configured dapp (voucher executor) can create tokens.
contract BondingTokenFactory {
    address public immutable dapp;
    BondingVault public immutable vault;
    BondingToken[] public tokens;

    event TokenCreated(address indexed token, string name, string symbol, uint256 totalSupply);

    constructor(address dapp_, address vault_) {
        require(dapp_ != address(0) && vault_ != address(0), "zero address");
        dapp = dapp_;
        vault = BondingVault(vault_);
    }

    /// @notice Create token and set vault round in one call. Callable only by dapp (via voucher).
    function createTokenAndSetRound(
        string calldata name_,
        string calldata symbol_,
        uint256 totalSupply_,
        bytes32 roundId_,
        address[] calldata participants_,
        uint256[] calldata amounts_
    ) external returns (address) {
        require(msg.sender == dapp, "only dapp");
        require(totalSupply_ > 0, "zero supply");
        BondingToken t = new BondingToken(name_, symbol_, totalSupply_, address(vault));
        tokens.push(t);
        vault.setRound(roundId_, address(t), participants_, amounts_);
        emit TokenCreated(address(t), name_, symbol_, totalSupply_);
        return address(t);
    }

    /// @notice Create a new token with total supply minted to the vault (no round). Callable only by dapp (via voucher).
    function createToken(
        string calldata name_,
        string calldata symbol_,
        uint256 totalSupply_
    ) external returns (address) {
        require(msg.sender == dapp, "only dapp");
        require(totalSupply_ > 0, "zero supply");
        BondingToken t = new BondingToken(name_, symbol_, totalSupply_, address(vault));
        tokens.push(t);
        emit TokenCreated(address(t), name_, symbol_, totalSupply_);
        return address(t);
    }

    function tokenCount() external view returns (uint256) {
        return tokens.length;
    }
}
