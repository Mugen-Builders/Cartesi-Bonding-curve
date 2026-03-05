from os import environ
import logging
import json
import requests

logging.basicConfig(level="INFO")
logger = logging.getLogger(__name__)

rollup_server = environ["ROLLUP_HTTP_SERVER_URL"]
logger.info(f"HTTP rollup_server url is {rollup_server}")

# Ether Portal address (same as frontend); inputs from this sender are treated as deposits
ETHER_PORTAL_ADDRESS = (environ.get("ETHER_PORTAL_ADDRESS", "0xFfdbe43d4c855BF7e0f105c400A50857f53AB044")).lower()

# Optional contract addresses for voucher emission (set via env in production)
TOKEN_FACTORY_ADDRESS = environ.get("TOKEN_FACTORY_ADDRESS", "")
VAULT_ADDRESS = environ.get("VAULT_ADDRESS", "")
PARTICIPANT_ALLOWLIST_ADDRESS = environ.get("PARTICIPANT_ALLOWLIST_ADDRESS", "")

# In-memory token store: token_id -> { curve_state: { supply, reserve_balance, price }, name, symbol }
tokens: dict = {}
# User balances (address lower -> wei)
balances: dict = {}
# token_id -> list of (sender_address, amount_bought)
purchases: dict = {}
_next_token_id = 0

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


def emit_voucher(destination: str, payload_hex: str) -> None:
    """Emit a voucher to be executed on-chain. payload_hex should be 0x-prefixed hex."""
    if not destination or not payload_hex:
        return
    requests.post(rollup_server + "/voucher", json={"destination": destination, "payload": payload_hex})
    logger.info("Voucher emitted to %s", destination)


def decode_ether_deposit(payload_hex: str) -> tuple:
    """Decode Ether deposit payload: (sender: str, value: int, exec_layer_data: bytes)."""
    try:
        from eth_abi import decode
    except ImportError:
        raise ValueError("eth_abi required for deposit decoding")
    h = payload_hex[2:] if payload_hex.startswith("0x") else payload_hex
    raw = bytes.fromhex(h)
    if len(raw) < 32 * 3:
        raise ValueError("payload too short for (address, uint256, bytes)")
    # ABI: (address, uint256, bytes) -> word0: address (right-pad 20B), word1: value, word2: offset to bytes
    addr_bytes = raw[12:32]  # address is last 20 bytes of first 32-byte word
    sender = "0x" + addr_bytes.hex()
    value = int.from_bytes(raw[32:64], "big")  # second word is uint256 value
    offset = int.from_bytes(raw[64:96], "big")  # third word is offset to dynamic bytes
    # bytes: at offset, length then data
    if offset + 32 <= len(raw):
        data_len = int.from_bytes(raw[offset : offset + 32], "big")
        data_start = offset + 32
        if data_start + data_len <= len(raw):
            exec_layer_data = raw[data_start : data_start + data_len]
        else:
            exec_layer_data = b""
    else:
        exec_layer_data = b""
    return (sender.lower(), value, exec_layer_data)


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


def handle_deposit(data: dict) -> str:
    """Credit sender balance from Ether deposit payload (ABI-encoded)."""
    global balances
    try:
        payload_hex = data.get("payload", "")
        sender, value, _ = decode_ether_deposit(payload_hex)
    except Exception as e:
        emit_report(f"Deposit decode error: {e}")
        return "reject"
    if value == 0:
        emit_report("Deposit value is 0")
        return "reject"
    balances[sender] = balances.get(sender, 0) + value
    emit_notice({
        "type": "deposit",
        "sender": sender,
        "value": value,
        "balance": balances[sender],
    })
    logger.info("Deposit: %s +%s wei, balance=%s", sender, value, balances[sender])
    return "accept"


def handle_buy(data: dict, msg_sender: str) -> str:
    """Execute a real buy: deduct cost from sender balance, update curve, record purchase."""
    global tokens, balances, purchases
    try:
        payload_str = hex2str(data["payload"])
        body = json.loads(payload_str)
    except (KeyError, json.JSONDecodeError, ValueError) as e:
        emit_report(f"Invalid payload: {e}")
        return "reject"
    if body.get("action") != "buy":
        emit_report("buy: wrong action")
        return "reject"
    token_id = str(body.get("token_id", ""))
    amount = body.get("amount")
    if token_id not in tokens or amount is None or amount <= 0:
        emit_report("buy: invalid token_id or amount")
        return "reject"
    sender = msg_sender.lower()
    balance = balances.get(sender, 0)
    token = tokens[token_id]
    cs = token["curve_state"]
    supply = float(cs["supply"])
    reserve_balance = float(cs["reserve_balance"])
    price = float(cs["price"])
    curve = make_curve_state(supply, reserve_balance, price)
    deposit_wei = curve.get_balance_deposit(amount)
    deposit_int = int(deposit_wei)
    if deposit_int <= 0:
        emit_report("buy: deposit amount too small")
        return "reject"
    if balance < deposit_int:
        emit_report(f"buy: insufficient balance (have {balance}, need {deposit_int})")
        return "reject"
    balances[sender] = balance - deposit_int
    curve.supply += amount
    curve.reserve_balance += deposit_wei
    curve.price = curve.get_price(curve.supply)
    if hasattr(curve, "_update_nm"):
        curve._update_nm()
    tokens[token_id]["curve_state"] = {
        "supply": curve.supply,
        "reserve_balance": curve.reserve_balance,
        "price": curve.price,
    }
    if token_id not in purchases:
        purchases[token_id] = []
    purchases[token_id].append((sender, amount))
    emit_notice({
        "type": "buy",
        "token_id": token_id,
        "sender": sender,
        "amount": amount,
        "deposit_wei": deposit_int,
        "new_price": curve.price,
        "new_supply": curve.supply,
    })
    logger.info("Buy: token=%s sender=%s amount=%s deposit=%s", token_id, sender, amount, deposit_int)
    return "accept"


def _function_selector(signature: str) -> bytes:
    """First 4 bytes of keccak256(signature)."""
    try:
        import sha3
        return sha3.keccak_256(signature.encode()).digest()[:4]
    except Exception:
        return bytes(4)


def _encode_voucher_create_token_and_set_round(
    name: str,
    symbol: str,
    total_supply: int,
    round_id_bytes: bytes,
    participants: list,
    amounts: list,
) -> str:
    """ABI-encode createTokenAndSetRound(string,string,uint256,bytes32,address[],uint256[]). Returns 0x-prefixed hex."""
    try:
        from eth_abi import encode
        selector = _function_selector("createTokenAndSetRound(string,string,uint256,bytes32,address[],uint256[])")
        # eth_abi expects address as 0x string or checksum; pass as str
        encoded = encode(
            ["string", "string", "uint256", "bytes32", "address[]", "uint256[]"],
            [name, symbol, total_supply, round_id_bytes, participants, amounts],
        )
        return "0x" + selector.hex() + encoded.hex()
    except Exception as e:
        logger.error("encode createTokenAndSetRound: %s", e)
        return ""




def _encode_voucher_set_participants(round_id_bytes: bytes, participants: list) -> str:
    """ABI-encode setParticipants(bytes32,address[])."""
    try:
        from eth_abi import encode
        selector = _function_selector("setParticipants(bytes32,address[])")
        encoded = encode(["bytes32", "address[]"], [round_id_bytes, participants])
        return "0x" + selector.hex() + encoded.hex()
    except Exception as e:
        logger.error("encode setParticipants: %s", e)
        return ""


def handle_complete_round(data: dict) -> str:
    """Emit vouchers: create token, set vault allocations, set participant allowlist."""
    global tokens, purchases
    try:
        payload_str = hex2str(data["payload"])
        body = json.loads(payload_str)
    except (KeyError, json.JSONDecodeError, ValueError) as e:
        emit_report(f"Invalid payload: {e}")
        return "reject"
    if body.get("action") != "complete_round":
        emit_report("complete_round: wrong action")
        return "reject"
    token_id = str(body.get("token_id", ""))
    if token_id not in tokens:
        emit_report("complete_round: token_id not found")
        return "reject"
    token = tokens[token_id]
    cs = token["curve_state"]
    total_supply = int(round(cs["supply"]))
    if total_supply <= 0:
        emit_report("complete_round: supply must be positive")
        return "reject"
    participant_list = purchases.get(token_id, [])
    if not participant_list:
        emit_report("complete_round: no participants to allocate")
        return "reject"
    # Build unique participants and amounts (sum per address)
    from collections import defaultdict
    acc = defaultdict(lambda: 0.0)
    for addr, amt in participant_list:
        acc[addr] += amt
    participants = list(acc.keys())
    amounts = [int(round(acc[a])) for a in participants]
    if sum(amounts) > total_supply:
        emit_report("complete_round: total allocations exceed supply")
        return "reject"
    round_id = ("bonding_" + token_id).encode().ljust(32, b"\x00")[:32]
    name = token.get("name", "")
    symbol = token.get("symbol", "")
    emit_notice({
        "type": "round_complete",
        "token_id": token_id,
        "name": name,
        "symbol": symbol,
        "total_supply": total_supply,
        "participants": participants,
        "amounts": amounts,
    })
    if TOKEN_FACTORY_ADDRESS:
        payload1 = _encode_voucher_create_token_and_set_round(
            name, symbol, total_supply, round_id, participants, amounts
        )
        if payload1:
            emit_voucher(TOKEN_FACTORY_ADDRESS, payload1)
    if PARTICIPANT_ALLOWLIST_ADDRESS:
        payload3 = _encode_voucher_set_participants(round_id, participants)
        if payload3:
            emit_voucher(PARTICIPANT_ALLOWLIST_ADDRESS, payload3)
    return "accept"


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
    logger.info("Received advance request")
    metadata = data.get("metadata") or {}
    msg_sender = (metadata.get("msg_sender") or "").lower()

    # Ether deposit: payload is ABI-encoded (sender, value, execLayerData)
    if msg_sender == ETHER_PORTAL_ADDRESS:
        return handle_deposit(data)

    # Application input: JSON payload with action
    try:
        body = payload_to_obj(data["payload"])
    except (KeyError, ValueError) as e:
        logger.error("Invalid JSON payload: %s", e)
        emit_report(f"Invalid JSON payload: {e}")
        return "reject"

    action = body.get("action")
    if action == "create_token":
        return handle_create_token(data)
    if action == "buy":
        return handle_buy(data, msg_sender)
    if action == "complete_round":
        return handle_complete_round(data)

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
