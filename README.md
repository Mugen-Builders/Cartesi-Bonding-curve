<div align="center">
    <h1>Cartesi Bonding Curve Integration</h1>
    <i>Sample bonding curve implementation</i>
</div>
<div align="center">
  Learn how to implement bondong curves into your cartesi applications.
</div>

<div align="center">
  
  <a href="">[![Static Badge](https://img.shields.io/badge/cartesi--rollups-1.5.0-5bd1d7)](https://docs.cartesi.io/cartesi-rollups/1.5/)</a>
  <a href="">[![Static Badge](https://img.shields.io/badge/Chainlink-green)](https://Chainlinklabs.org/B)</a>
</div>


# Token Launchpad and Bonding Curve Price Simulator

A Cartesi DApp that acts as a simple token launchpad and price simulator using a Bancor-style bonding curve (via the [conding](https://github.com/bonding-curves/conding) library). Users can create tokens and run buy/sell simulations; the app emits notices containing price-curve data for frontend graphing.

## Features

- **Create Token** – Register a token with bonding curve parameters (initial supply, price, reserve balance). Stored in memory by `token_id`.
- **Simulate Purchase** – Run a sequence of buys and sells with random amounts in configurable ranges; receive a notice with `points` (step, supply, price, action) to plot the price curve on the frontend.

## Input (Advance payload)

The advance input payload must be **hex-encoded JSON** (UTF-8 string converted to hex, with or without `0x` prefix).

### Create Token

```json
{
  "action": "create_token",
  "name": "MyToken",
  "symbol": "MTK",
  "initial_supply": 80,
  "initial_price": 2,
  "reserve_balance": 40
}
```

- `name`, `symbol` – optional.
- `initial_supply` – must be ≥ 1.
- `initial_price`, `reserve_balance` – must be > 0.

Response: request is accepted and a notice is emitted with `type: "token_created"` and the token parameters (including `token_id`).

### Simulate Purchase

```json
{
  "action": "simulate_purchase",
  "token_id": "0",
  "num_buys": 10,
  "num_sells": 3,
  "buy_amount_min": 1,
  "buy_amount_max": 5,
  "sell_amount_min": 1,
  "sell_amount_max": 3
}
```

- `token_id` – must match an existing token (e.g. from a previous create_token).
- `num_buys`, `num_sells` – number of buy and sell steps (≥ 0, capped at 1000).
- `buy_amount_min`, `buy_amount_max` – range for token amount per buy.
- `sell_amount_min`, `sell_amount_max` – range for token amount per sell. Sell amounts are clamped so supply stays positive.

Simulation order: **randomised** — buy and sell steps are shuffled so the chart looks more realistic (not all buys then all sells). Amounts per step are chosen uniformly at random in the given ranges.

Response: request is accepted and **one notice** is emitted with `type: "price_curve"` and a `points` array for plotting.

## Notice payloads (for frontend)

Notices carry a **hex-encoded JSON** payload. Decode hex to UTF-8, then parse JSON.

### Token created

```json
{
  "type": "token_created",
  "token_id": "0",
  "name": "MyToken",
  "symbol": "MTK",
  "initial_supply": 80,
  "initial_price": 2,
  "reserve_balance": 40
}
```

### Price curve (simulation result)

```json
{
  "type": "price_curve",
  "notice_id": 0,
  "token_id": "0",
  "points": [
    { "step": 0, "supply": 80, "price": 2.0, "action": "initial" },
    { "step": 1, "supply": 81, "price": 2.02, "action": "buy" },
    { "step": 2, "supply": 79, "price": 1.98, "action": "sell" }
  ]
}
```

- `notice_id` – unique, incrementing id for this notice; use it to sort notices (e.g. for plotting multiple simulations in order).
- `token_id` – token this curve belongs to.
- `total_buys`, `total_sells`, `total_transactions` – counts from this simulation (for display on the frontend).
- `step` – simulation step index (0 = initial state).
- `supply` – token supply after that step.
- `price` – price after that step.
- `action` – `"initial"`, `"buy"`, or `"sell"`.

## Frontend plotting

1. Subscribe to or query notices for the dapp.
2. Decode each notice payload: hex → UTF-8 string → JSON.
3. If `type === "price_curve"`, sort notices by `notice_id` so the graph reflects the order simulations were run.
4. Use `payload.points` to plot:
   - **Price vs step** – `points.map(p => [p.step, p.price])`
   - **Price vs supply** – `points.map(p => [p.supply, p.price])`
5. Optionally color or label segments by `action` (initial / buy / sell).

## Bonding curve

The curve is Bancor-style (from the conding library’s `conding.pamm.bancor.BondingCurve`). If conding is not available (e.g. on some environments), the dapp uses the same formulas internally so behavior is unchanged.

## State

Token state is kept **in memory** and keyed by `token_id`. After each **simulate_purchase**, the token’s curve state (supply, reserve_balance, price) is updated to the end of that simulation, so the next simulation for the same token starts from where the previous one left off. State is not persisted across machine restarts.

## Running the application

The application entrypoint is `dapp.py`. Use the Cartesi rollup stack to run the node and send advance requests with the hex-encoded JSON payloads above.
