from os import environ
import logging
import json
import random
import requests

logging.basicConfig(level="INFO")
logger = logging.getLogger(__name__)

rollup_server = environ["ROLLUP_HTTP_SERVER_URL"]
logger.info(f"HTTP rollup_server url is {rollup_server}")

# In-memory token store: token_id -> { curve_state: { supply, reserve_balance, price }, name, symbol }
tokens: dict = {}
_next_token_id = 0
_next_notice_id = 0

# ========== BONDING CURVE LIBRARY (conding) ==========
# Import conding.pamm.bancor.BondingCurve; fallback to in-dapp Bancor math if import fails
try:
    from conding.pamm.bancor import BondingCurve
    _use_conding = True
except Exception as e:
    logger.warning(f"Conding not available ({e}), using built-in Bancor math")
    _use_conding = False
    BondingCurve = None
# =====================================================


def hex2str(hex_payload: str) -> str:
    """Decode hex payload (with or without 0x) to UTF-8 string."""
    h = hex_payload[2:] if hex_payload.startswith("0x") else hex_payload
    return bytes.fromhex(h).decode("utf-8")


def str2hex(s: str) -> str:
    """Encode string to hex with 0x prefix for notice/report payloads."""
    return "0x" + s.encode("utf-8").hex()


def emit_notice(payload_obj: dict) -> None:
    """Emit a notice with JSON payload."""
    payload_hex = str2hex(json.dumps(payload_obj))
    requests.post(rollup_server + "/notice", json={"payload": payload_hex})
    logger.info("Notice emitted")


def emit_report(message: str) -> None:
    """Emit a report (e.g. error message)."""
    requests.post(rollup_server + "/report", json={"payload": str2hex(message)})
    logger.info("Report emitted")


# ========== BONDING CURVE: create curve from (supply, reserve_balance, price) ==========
def make_curve_state(supply: float, reserve_balance: float, price: float):
    """Build a BondingCurve from state (conding or fallback with same API)."""
    if _use_conding and BondingCurve is not None:
        return BondingCurve(supply=supply, reserve_balance=reserve_balance, price=price)
    # Fallback: minimal Bancor-style curve (same formulas as conding pamm.bancor)
    class _Curve:
        def __init__(self, supply, reserve_balance, price):
            self.supply = supply
            self.reserve_balance = reserve_balance
            self.price = price
            self._update_nm()

        def _update_nm(self):
            marketcap = self.price * self.supply
            if marketcap <= 0:
                return
            self.reserve_ratio = self.reserve_balance / marketcap
            self.n = (1 / self.reserve_ratio) - 1
            self.m = self.price / (self.supply ** self.n) if self.supply > 0 else self.price

        def get_price(self, supply):
            return self.m * (supply ** self.n) if supply > 0 else 0

        def get_reserve_balance(self, supply):
            return self.reserve_ratio * self.get_price(supply) * supply

        def get_balance_deposit(self, mint_amount):
            return self.get_reserve_balance(self.supply + mint_amount) - self.reserve_balance

        def get_balance_return(self, burn_amount):
            return self.reserve_balance - self.get_reserve_balance(self.supply - burn_amount)
    return _Curve(supply, reserve_balance, price)
# ========================================================================================


def handle_create_token(data: dict) -> str:
    logger.info(f"Received create_token request data {data}")
    """Parse create_token payload, store token, optionally emit notice."""
    global _next_token_id
    try:
        payload_str = hex2str(data["payload"])
        body = json.loads(payload_str)
    except (KeyError, json.JSONDecodeError, ValueError) as e:
        emit_report(f"Invalid payload: {e}")
        return "reject"

    if body.get("action") != "create_token":
        emit_report("create_token: missing or wrong action")
        return "reject"

    name = body.get("name", "")
    symbol = body.get("symbol", "")
    initial_supply = body.get("initial_supply")
    initial_price = body.get("initial_price")
    reserve_balance = body.get("reserve_balance")

    if initial_supply is None or initial_price is None or reserve_balance is None:
        emit_report("create_token: missing initial_supply, initial_price, or reserve_balance")
        return "reject"
    if initial_supply < 1 or initial_price <= 0 or reserve_balance <= 0:
        emit_report("create_token: initial_supply >= 1, initial_price > 0, reserve_balance > 0 required")
        return "reject"

    supply_f = float(initial_supply)
    price_f = float(initial_price)
    reserve_f = float(reserve_balance)
    marketcap = price_f * supply_f
    reserve_ratio = reserve_f / marketcap if marketcap > 0 else 0
    # Require reserve_ratio in [0.05, 0.99] so curve exponent n stays bounded and supply**n does not overflow
    if reserve_ratio < 0.05 or reserve_ratio > 0.99:
        emit_report(
            "create_token: reserve_balance / (initial_price * initial_supply) must be between 0.05 and 0.99. "
            "For large supply, use a proportionally larger reserve_balance (e.g. reserve >= 0.05 * price * supply)."
        )
        return "reject"

    # --- Bonding curve: create curve and read initial state ---
    try:
        curve = make_curve_state(supply_f, reserve_f, price_f)
        if not (float("-inf") < curve.price < float("inf")):
            raise OverflowError("curve price overflow")
    except (OverflowError, ValueError) as e:
        emit_report(f"create_token: curve parameters cause numerical overflow. Use a larger reserve_balance. ({e})")
        return "reject"

    token_id = str(_next_token_id)
    _next_token_id += 1
    snapshot = {
        "curve_state": {
            "supply": curve.supply,
            "reserve_balance": curve.reserve_balance,
            "price": curve.price,
        },
        "name": name,
        "symbol": symbol,
    }
    tokens[token_id] = snapshot

    emit_notice({
        "type": "token_created",
        "token_id": token_id,
        "name": name,
        "symbol": symbol,
        "initial_supply": initial_supply,
        "initial_price": initial_price,
        "reserve_balance": reserve_balance,
    })
    logger.info(f"Token created: {token_id}, {name}, {symbol}, {initial_supply}, {initial_price}, {reserve_balance}")
    return "accept"


def handle_simulate_purchase(data: dict) -> str:
    """Run buy/sell simulation, emit one notice with price_curve points."""
    try:
        payload_str = hex2str(data["payload"])
        body = json.loads(payload_str)
    except (KeyError, json.JSONDecodeError, ValueError) as e:
        emit_report(f"Invalid payload: {e}")
        return "reject"

    if body.get("action") != "simulate_purchase":
        emit_report("simulate_purchase: missing or wrong action")
        return "reject"

    token_id = body.get("token_id")
    if token_id is None or str(token_id) not in tokens:
        emit_report(f"simulate_purchase: token_id not found: {token_id}")
        return "reject"

    token = tokens[str(token_id)]
    cs = token["curve_state"]
    supply = float(cs["supply"])
    reserve_balance = float(cs["reserve_balance"])
    price = float(cs["price"])

    num_buys = body.get("num_buys", 0)
    num_sells = body.get("num_sells", 0)
    buy_min = body.get("buy_amount_min", 0)
    buy_max = body.get("buy_amount_max", 0)
    sell_min = body.get("sell_amount_min", 0)
    sell_max = body.get("sell_amount_max", 0)

    if num_buys < 0 or num_sells < 0:
        emit_report("simulate_purchase: num_buys and num_sells must be >= 0")
        return "reject"
    if num_buys > 1000 or num_sells > 1000:
        emit_report("simulate_purchase: num_buys and num_sells capped at 1000")
        return "reject"
    if buy_min < 0 or buy_max < buy_min or sell_min < 0 or sell_max < sell_min:
        emit_report("simulate_purchase: invalid amount ranges")
        return "reject"

    # --- Bonding curve: rebuild curve from stored state ---
    curve = make_curve_state(supply, reserve_balance, price)
    points = [{"step": 0, "supply": supply, "price": price, "action": "initial"}]
    step = 1

    def sample_buy():
        if buy_max <= buy_min:
            return buy_min if buy_min > 0 else 0.01
        return random.uniform(buy_min, buy_max)

    def sample_sell(max_sell):
        if max_sell <= 0:
            return 0
        if sell_max <= sell_min:
            amt = sell_min
        else:
            amt = random.uniform(sell_min, sell_max)
        return min(amt, max_sell)

    # Randomised order: interleave buys and sells so the chart looks more realistic
    ops = [("buy", None)] * num_buys + [("sell", None)] * num_sells
    random.shuffle(ops)

    # --- Bonding curve: apply buys/sells (get_balance_deposit, get_price, get_balance_return) ---
    for op_type, _ in ops:
        if op_type == "buy":
            amount = sample_buy()
            if amount <= 0:
                continue
            deposit = curve.get_balance_deposit(amount)
            curve.supply += amount
            curve.reserve_balance += deposit
            curve.price = curve.get_price(curve.supply)
            if hasattr(curve, "_update_nm"):
                curve._update_nm()
            points.append({"step": step, "supply": curve.supply, "price": curve.price, "action": "buy"})
            step += 1
        else:
            max_sell = curve.supply - 0.001  # keep supply positive
            if max_sell <= 0:
                continue
            amount = sample_sell(max_sell)
            if amount <= 0:
                continue
            balance_return = curve.get_balance_return(amount)
            curve.supply -= amount
            curve.reserve_balance -= balance_return
            curve.price = curve.get_price(curve.supply) if curve.supply > 0 else 0
            if hasattr(curve, "_update_nm"):
                curve._update_nm()
            points.append({"step": step, "supply": curve.supply, "price": curve.price, "action": "sell"})
            step += 1

    total_buys = sum(1 for p in points if p["action"] == "buy")
    total_sells = sum(1 for p in points if p["action"] == "sell")

    # --- Bonding curve: persist final state (supply, reserve_balance, price) for next run ---
    tokens[str(token_id)]["curve_state"] = {
        "supply": curve.supply,
        "reserve_balance": curve.reserve_balance,
        "price": curve.price,
    }

    global _next_notice_id
    notice_id = _next_notice_id
    _next_notice_id += 1
    emit_notice({
        "type": "price_curve",
        "notice_id": notice_id,
        "token_id": str(token_id),
        "points": points,
        "total_buys": total_buys,
        "total_sells": total_sells,
        "total_transactions": total_buys + total_sells,
        "supply": curve.supply,
        "reserve_balance": curve.reserve_balance,
        "price": curve.price,
    })
    return "accept"


def payload_to_obj(payload_hex: str):
    """
    Decode hex payload (with or without 0x) into a Python dict via JSON.
    Raises ValueError with a helpful message if decoding/parsing fails.
    """
    if not isinstance(payload_hex, str):
        raise ValueError("payload must be a hex string")

    h = payload_hex[2:] if payload_hex.startswith("0x") else payload_hex

    try:
        raw = bytes.fromhex(h)
    except ValueError as e:
        raise ValueError(f"payload is not valid hex: {e}") from e

    try:
        s = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise ValueError(f"payload is not valid UTF-8: {e}") from e

    try:
        obj = json.loads(s)
    except json.JSONDecodeError as e:
        snippet = s[:240].replace("\n", "\\n")
        raise ValueError(
            f"payload is not valid JSON: {e}. "
            f"Decoded starts with: '{snippet}'. "
            f"Expected JSON like: {{\"action\":\"create_token\", ...}}"
        ) from e

    if not isinstance(obj, dict):
        raise ValueError("payload JSON must be an object (top-level dict)")

    return obj

def handle_advance(data: dict) -> str:
    logger.info(f"Received advance request data {data}")
    try:
        body = payload_to_obj(data["payload"])
    except (KeyError, ValueError) as e:
        logger.error(f"Invalid JSON payload: {e}")
        emit_report(f"Invalid JSON payload: {e}")
        return "reject"

    action = body.get("action")
    if action == "create_token":
        return handle_create_token(data)
    if action == "simulate_purchase":
        return handle_simulate_purchase(data)

    emit_report(f"Unknown action: {action}")
    return "reject"


def handle_inspect(data: dict) -> str:
    logger.info(f"Received inspect request data {data}")
    return "accept"


handlers = {
    "advance_state": handle_advance,
    "inspect_state": handle_inspect,
}

finish = {"status": "accept"}

while True:
    logger.info("Sending finish")
    response = requests.post(rollup_server + "/finish", json=finish)
    logger.info(f"Received finish status {response.status_code}")
    if response.status_code == 202:
        logger.info("No pending rollup request, trying again")
    else:
        rollup_request = response.json()
        data = rollup_request["data"]
        handler = handlers[rollup_request["request_type"]]
        finish["status"] = handler(rollup_request["data"])
