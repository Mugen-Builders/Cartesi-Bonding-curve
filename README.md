<div align="center">
    <h1>Cartesi Bonding Curve Integration</h1>
    <i>Token launchpad and bonding curve price simulator</i>
</div>

<div align="center">
  Learn how to implement bonding curves into your Cartesi applications.
</div>

<div align="center">

  <a href="">[![Static Badge](https://img.shields.io/badge/cartesi--rollups-1.5.0-5bd1d7)](https://docs.cartesi.io/cartesi-rollups/1.5/)</a>
  <a href="">[![Static Badge](https://img.shields.io/badge/bondingCurve-green)](https://bonding-curve)</a>
</div>

Welcome to the **Cartesi Bonding Curve Integration** repository! This dApp is a token launchpad and price simulator using a Bancor-style bonding curve (via the [conding](https://github.com/bonding-curves/conding) library). Users can create tokens and run buy/sell simulations; the app emits notices containing price-curve data for frontend graphing.

<p align="center">
  <img src="img/price_chart.png" alt="Bonding Curve Price Chart" width="100%"/>
</p>

<p align="center">
  <img src="img/token_details.png" alt="Bonding Curve Price Chart" width="100%"/>
</p>

## Repository Structure

-   **[v2.0/bonding-curve-demo](./v2.0/bonding-curve-demo/):** The dApp backend. A Python Cartesi Rollups application that implements the bonding curve logic and handles create-token and simulate-purchase inputs.
-   **[frontend](./frontend/):** The React-based frontend that interacts with the Cartesi Rollups via the deployed smart contract and visualizes price curves.

## Index

1.  **Introduction to Cartesi**
2.  **Introduction to Bonding Curves**
3.  **Understanding the dApp**
4.  **Input & Notice Payloads**
5.  **Running the Backend**
6.  **Mounting the Frontend**
7.  **Showcase: The dApp in Action**

----------

## 1. Introduction to Cartesi

**Cartesi** is a layer-2 solution that allows developers to run complex computations offchain, leveraging a Linux environment to process data in a scalable and secure manner. By using Cartesi Rollups, you can offload heavy processing from the blockchain, ensuring that your dApps are both cost effective and performant.

## 2. Introduction to Bonding Curves

A **bonding curve** defines a mathematical relationship between token supply and price. This dApp uses a Bancor-style curve (from the conding library’s `conding.pamm.bancor.BondingCurve`). If conding is not available in some environments, the dApp uses the same formulas internally so behavior is unchanged. The curve allows users to simulate buys and sells and receive a sequence of (supply, price) points for plotting.

## 3. Understanding the dApp

### 3.1 Features

-   **Create Token** – Register a token with bonding curve parameters (initial supply, price, reserve balance). Stored in memory by `token_id`.
-   **Simulate Purchase** – Run a sequence of buys and sells with configurable amounts; receive a notice with `points` (step, supply, price, action) to plot the price curve on the frontend.

### 3.2 Backend: Bonding curve usage

In `v2.0/bonding-curve-demo/dapp.py`, all interaction with the bonding curve is marked with comments:

| Location | What it does |
|----------|----------------|
| **Import block** | Imports `conding.pamm.bancor.BondingCurve`; sets `_use_conding` or uses fallback. |
| **`make_curve_state()`** | Builds a curve from `(supply, reserve_balance, price)` — either `BondingCurve(...)` or the in-dapp `_Curve` with same API (`get_price`, `get_balance_deposit`, `get_balance_return`). |
| **`handle_create_token`** | Calls `make_curve_state`, checks `curve.price` for overflow, then reads `curve.supply`, `curve.reserve_balance`, `curve.price` into stored `curve_state`. |
| **`handle_simulate_purchase`** | Rebuilds curve from stored state; for each buy/sell updates supply/reserve/price and persists final state back to the token. |

Search for `BONDING CURVE` or `Bonding curve` in `dapp.py` to jump to these sections.

### 3.3 State

Token state is kept **in memory** and keyed by `token_id`. After each **simulate_purchase**, the token’s curve state (supply, reserve_balance, price) is updated to the end of that simulation, so the next simulation for the same token starts from where the previous one left off. State is not persisted across machine restarts.

----------

## 4. Input & Notice Payloads

The advance input payload must be **hex-encoded JSON** (UTF-8 string converted to hex, with or without `0x` prefix). Notices carry **hex-encoded JSON**; decode hex to UTF-8, then parse JSON.

### 4.1 Create Token (input)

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

-   `name`, `symbol` – optional.
-   `initial_supply` – must be ≥ 1.
-   `initial_price`, `reserve_balance` – must be > 0.

Response: a notice with `type: "token_created"` and the token parameters (including `token_id`).

### 4.2 Simulate Purchase (input)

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

-   `token_id` – must match an existing token.
-   `num_buys`, `num_sells` – number of buy and sell steps (≥ 0, capped at 1000).
-   `buy_amount_min`, `buy_amount_max` – range for token amount per buy.
-   `sell_amount_min`, `sell_amount_max` – range per sell; sell amounts are clamped so supply stays positive.

Simulation order is **randomised** (buy and sell steps are shuffled). Response: one notice with `type: "price_curve"` and a `points` array for plotting.

### 4.3 Notice: Token created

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

### 4.4 Notice: Price curve (simulation result)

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

-   `notice_id` – unique, incrementing id; use to sort notices (e.g. for plotting multiple simulations in order).
-   `step` – simulation step index (0 = initial state).
-   `supply`, `price` – token supply and price after that step.
-   `action` – `"initial"`, `"buy"`, or `"sell"`.

### 4.5 Frontend plotting

1.  Subscribe to or query notices for the dApp.
2.  Decode each notice payload: hex → UTF-8 string → JSON.
3.  If `type === "price_curve"`, sort notices by `notice_id`.
4.  Use `payload.points` to plot **price vs step** or **price vs supply**; optionally color by `action`.

----------

## 5. Running the Backend

Use the Cartesi CLI **2.0.x alpha** to build and run the backend. The application entrypoint is `dapp.py` in `v2.0/bonding-curve-demo/`.

1.  **Ensure Docker is running** on your machine.
2.  **Navigate to the backend directory:**
    ```bash
    cd v2.0/bonding-curve-demo
    ```
3.  **Build the machine image:**
    ```bash
    cartesi build
    ```
    Wait for the build to complete successfully.
4.  **Start the application:**
    ```bash
    cartesi run
    ```
5.  **Note the application and RPC addresses** shown in the terminal when the application starts. You will need the rollup RPC URL when configuring the frontend (e.g. in `.env`).

### 5.1 Optional: Use the conding library (riscv64 wheels)

By default the backend uses the in-dapp Bancor math (same formulas as conding). To use the **conding** library instead, you can build linux/riscv64 wheels and place them in the backend so the Docker image installs them:

1.  Ensure Docker Buildx and QEMU for riscv64 are available (e.g. `docker run --privileged --rm tonistiigi/binfmt --install all`).
2.  From `v2.0/bonding-curve-demo/`, run:
    ```bash
    ./build-wheels.sh
    ```
    This builds wheels for conding and its dependencies; it can take a long time (emulation and possible source builds).
3.  Rebuild the dApp image (`cartesi build`). The image will install the wheels from `wheels/` and conding will be used at runtime.

See `v2.0/bonding-curve-demo/BUILD_WHEELS.md` for more detail.

----------



## 6. Mounting the Frontend

1.  **Navigate to frontend directory:**
    ```bash
    cd frontend
    ```
2.  **Install dependencies:**
    ```bash
    npm install
    ```
3.  **Configure environment:** Copy `.env.example` to `.env` and set the contract address and rollup RPC URL as needed.
4.  **Run the frontend:**
    ```bash
    npm run dev
    ```
    This launches the React application that interacts with your deployed smart contract and Cartesi Rollups node.

----------

## 7. Showcase: The dApp in Action

Once the backend and frontend are running:

-   **Create a token:** Use the frontend to create a token with initial supply, price, and reserve balance. The dApp emits a `token_created` notice.
-   **Simulate buys and sells:** Run a simulation for a token. The backend processes the sequence and updates the curve state; a `price_curve` notice is emitted with `points` for the chart.
-   **View results:** The frontend decodes notices and plots price vs step or price vs supply, so you can see how the bonding curve behaves under simulated trading.

----------
