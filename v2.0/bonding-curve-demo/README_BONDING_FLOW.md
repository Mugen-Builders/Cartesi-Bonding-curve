# Bonding Curve: Real Deposits, Buys, and Vouchers

This document describes the flow added to the bonding curve dapp: real ETH deposits, on-curve buys, and voucher emission on round completion (token creation, vault allocations, participant allowlist).

## Backend (dapp.py)

- **Deposits**: When an advance input comes from the Ether Portal (`msg_sender == ETHER_PORTAL_ADDRESS`), the payload is ABI-decoded as `(address sender, uint256 value, bytes execLayerData)`. The sender’s balance (in wei) is credited.
- **Buys**: A JSON input `{ "action": "buy", "token_id": "<id>", "amount": <number> }` from a user address deducts the curve cost (in wei) from that user’s balance, updates the token’s bonding curve state, and records the purchase for that round.
- **Complete round**: A JSON input `{ "action": "complete_round", "token_id": "<id>" }` emits vouchers (if the corresponding env addresses are set):
  1. **Token factory**: `createTokenAndSetRound(name, symbol, totalSupply, roundId, participants[], amounts[])` — creates an ERC20, mints full supply to the vault, and calls the vault’s `setRound(roundId, token, participants, amounts)`.
  2. **Participant allowlist**: `setParticipants(roundId, participants[])` — registers participants for discounted fees (e.g. Uniswap hook).

Round ID is derived as `("bonding_" + token_id).encode().ljust(32, b'\x00')[:32]` (same as frontend `roundIdFromTokenId`).

### Environment variables

- `ETHER_PORTAL_ADDRESS` — Ether Portal contract address (default: Cartesi testnet portal).
- `TOKEN_FACTORY_ADDRESS` — BondingTokenFactory address; if set, complete_round emits the createTokenAndSetRound voucher.
- `VAULT_ADDRESS` — Not used for voucher payload (vault is called by the factory); can be used for other tooling.
- `PARTICIPANT_ALLOWLIST_ADDRESS` — If set, complete_round emits the setParticipants voucher.

## Contracts (see `contracts/src/`)

1. **BondingToken** — ERC20 created by the factory; full supply minted to the vault.
2. **BondingTokenFactory** — Deployed with `dapp` (Cartesi dapp / voucher executor) and `vault`. `createTokenAndSetRound(...)` creates a token, mints to the vault, and calls `vault.setRound(roundId, token, participants, amounts)`.
3. **BondingVault** — Holds allocations per round/token/user. Only the dapp can call `setRound`. Users call `claim(roundId)` to receive their tokens.
4. **ParticipantAllowlist** — Stores participants per round; used by a Uniswap hook or custom router for discounted fees.
5. **LiquidityMigrator** — Placeholder for migrating liquidity (e.g. token + ETH) to a Uniswap pool; can be extended to create a pool and add liquidity when vouchers are executed.

### Deploy order

1. Deploy **BondingVault**(dappAddress).
2. Deploy **ParticipantAllowlist**(dappAddress).
3. Deploy **BondingTokenFactory**(dappAddress, vaultAddress).
4. Set in the backend env: `TOKEN_FACTORY_ADDRESS`, `PARTICIPANT_ALLOWLIST_ADDRESS` (and optionally `VAULT_ADDRESS` for reference).
5. Set in the frontend (or env): `VITE_VAULT_ADDRESS` so users can claim.

## Frontend

- **Deposit**: Uses Ether Portal `depositEther(dappAddress, "0x")` with `value` in wei.
- **Buy**: Sends JSON `{ action: "buy", token_id, amount }` via InputBox; backend debits balance and updates the curve.
- **Complete round**: Button sends `{ action: "complete_round", token_id }`; backend emits vouchers.
- **Claim**: When `VITE_VAULT_ADDRESS` is set and a round_complete notice exists for the token, **ClaimCard** shows and users can call `vault.claim(roundId)` to receive their tokens.

## Uniswap hook and liquidity

The **ParticipantAllowlist** contract is intended to be used by a Uniswap v4 (or custom) pool hook so that addresses in `isParticipant(roundId, user)` get discounted fees. Creating the pool and adding liquidity (e.g. from the curve’s reserve) can be done by:

- A separate voucher that calls a **LiquidityMigrator** or Uniswap router with token + ETH (e.g. from the dapp or a designated funder after the token is created), or
- Extending the factory/vault flow to mint a liquidity portion and transfer it to a migrator contract.

The current code leaves liquidity migration and the actual Uniswap hook implementation as the next step; the allowlist and vault/claim flow are in place for participants to claim tokens and to be identified for fee discounts.
