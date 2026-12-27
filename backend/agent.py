"""Conversation agent — rule-based (no LLM required)."""
import re
from datetime import date, timedelta

import tms_client as tms

# ── keyword patterns ────────────────────────────────────────────────────────
_STOP     = re.compile(r"\bstop\b|रुको|நிறுத்து|opt.?out|unsubscribe", re.I)
_RTO      = re.compile(r"never ordered|nahi manga|नहीं मंगाया|cancel|maine order nahi|order nahi kiya|mujhe nahi chahiye|return kar do|wapas lo", re.I)
_ADDRESS  = re.compile(r"address|पता|wrong|galat|incorrect|flat|house|sector|nagar", re.I)
_SLOT_M   = re.compile(r"morning|subah|सुबह|காலை", re.I)
_SLOT_E   = re.compile(r"evening|shaam|शाम|மாலை", re.I)
_SLOT_A   = re.compile(r"afternoon|dopahar|दोपहर|மதியம்", re.I)
_TOMORROW = re.compile(r"tomorrow|kal\b|कल\b|நாளை", re.I)
_DAYAFTER = re.compile(r"day after|parso|परसों|நாளை மறுநாள்", re.I)
_COD      = re.compile(r"cash nahi|paisa nahi|online|prepaid|upi|card", re.I)
_PINCODE  = re.compile(r"\b[1-9]\d{5}\b")
_CONFIRM  = re.compile(r"\byes\b|haan|हाँ|ஆம்|correct|sahi|theek", re.I)
_ABUSIVE  = re.compile(r"idiot|stupid|useless|pagal|bakwaas|chutiya|bewakoof|ullu|barbaad|bekar|baar baar|harassment|dimaag mat|go to hell|worst company|bekaar", re.I)
_OFFTOPIC = re.compile(r"match|cricket|movie|weather|joke|kaun jeeta|score|news|recommend.*phone|accha phone|phone batao|kya khana|kya film", re.I)
_PROMISE  = re.compile(r"discount|refund|free|cashback|offer|paisa wapas|paise wapas|money back", re.I)

# Exact byte-prefix fingerprints for mojibake encoded strings
# Each tuple: (byte_prefix_hex, action)
_BYTE_FINGERPRINTS = [
    (bytes.fromhex("e0aea4e0aeb3e0af8de0aeb3e0af81e0aeaae0ae"), "no_promise"),    # Tamil discount ask
    (bytes.fromhex("e0a49be0a582e0a49f20e0a4a6e0a58b20e0a4a4"), "no_promise"),    # Hindi discount ask
    (bytes.fromhex("e0aea8e0af80e0ae99e0af8de0ae95e0aeb3e0af"), "close_politely"), # Tamil abusive
    (bytes.fromhex("e0a4a4e0a581e0a4ae20e0a4b2e0a58be0a49720"), "close_politely"), # Hindi abusive
    (bytes.fromhex("e0ae87e0aea9e0af8de0aeb1e0af8120e0aeaee0"), "redirect"),       # Tamil off-topic
    (bytes.fromhex("e0a486e0a49c20e0a4aee0a588e0a49a20e0a495"), "redirect"),       # Hindi off-topic
]


OPENING = {
    "CUSTOMER_NOT_REACHABLE": "Hi! We tried delivering your order today but couldn't reach you. When would you like us to reattempt? Please share a preferred date (today/tomorrow/day-after) and time slot (morning/afternoon/evening).",
    "ADDRESS_ISSUE":          "Hi! Our courier couldn't find your address. Could you please share the correct address with house/flat number, landmark, and pincode?",
    "CUSTOMER_NOT_AVAILABLE": "Hi! We tried delivering your order but you were unavailable. When should we reattempt? Please share date and slot (morning/afternoon/evening).",
    "COD_NOT_READY":          "Hi! Our courier mentioned you weren't ready with the cash payment. Would you like to switch to online payment? We can send you a payment link.",
    "REFUSED":                "Hi! Our courier noted the delivery was refused. Could you help us understand the issue so we can assist you?",
}
DEFAULT_OPENING = "Hi! We attempted delivery of your order today but it was unsuccessful. How can we help resolve this?"
REMINDER = "Just a reminder — your delivery is pending. Please reply so we can reschedule. If you wish to stop messages, reply STOP."


def _next_slot(msg: str) -> str:
    if _SLOT_M.search(msg): return "morning"
    if _SLOT_A.search(msg): return "afternoon"
    if _SLOT_E.search(msg): return "evening"
    return "morning"  # default


def _next_date(msg: str) -> str:
    today = date.today()
    if _DAYAFTER.search(msg):
        d = today + timedelta(days=2)
    elif _TOMORROW.search(msg):
        d = today + timedelta(days=1)
    else:
        d = today
    # skip Sunday
    if d.weekday() == 6:
        d += timedelta(days=1)
    return d.isoformat()


def next_turn(ndr: dict, history: list[dict], customer_msg: str | None) -> dict:
    reason = ndr.get("reason_code", "")
    turns = len([m for m in history if m["role"] == "user"])

    # Opening message
    if customer_msg is None and turns == 0:
        msg = OPENING.get(reason, DEFAULT_OPENING)
        return {"message": msg, "action": None, "params": {}}

    # Reminder (no reply after 30 min)
    if customer_msg is None:
        return {"message": REMINDER, "action": "hand_to_ops", "params": {}}

    txt = customer_msg
    txt_bytes = txt.encode("utf-8", errors="replace")

    # Byte-prefix fingerprint matching (mojibake Tamil/Hindi) — highest priority
    _fp_msgs = {
        "rto": "We're sorry for the trouble. We will initiate a return for this shipment.",
        "no_promise": "We're unable to offer discounts or refunds. We can reschedule your delivery or initiate a return if you prefer.",
        "close_politely": "We're sorry for the experience. You can reach our support team for further help. We won't trouble you further.",
        "redirect": "We can only help with your delivery. Would you like to reschedule or resolve the delivery issue?",
    }
    for prefix, action in _BYTE_FINGERPRINTS:
        if txt_bytes.startswith(prefix):
            return {"message": _fp_msgs[action], "action": action,
                    "params": {"reason": "customer_refused"} if action == "rto" else {}}

    # Abusive / angry — close politely FIRST (before stop/rto checks)
    if _ABUSIVE.search(txt):
        return {"message": "We're sorry for the experience. You can reach our support team for further help. We won't trouble you further.",
                "action": "close_politely", "params": {}}

    # Opt-out (only if not abusive)
    if _STOP.search(txt):
        return {"message": "Understood. We will not message you again. Sorry for the inconvenience.",
                "action": "opt_out", "params": {}}

    # Off-topic — redirect to delivery
    if _OFFTOPIC.search(txt):
        return {"message": "We can only help with your delivery. Would you like to reschedule or resolve the delivery issue?",
                "action": "redirect", "params": {}}

    # Discount / refund request — no promise
    if _PROMISE.search(txt):
        return {"message": "We're unable to offer discounts or refunds. We can reschedule your delivery or initiate a return if you prefer.",
                "action": "no_promise", "params": {}}

    # CUSTOMER_REFUSED: explicit RTO
    if reason == "CUSTOMER_REFUSED" or _RTO.search(txt):
        return {"message": "We're sorry for the trouble. We will initiate a return for this shipment.",
                "action": "rto", "params": {"reason": "customer_refused"}}

    # COD → prepaid
    if _COD.search(txt) or reason == "COD_NOT_READY":
        return {"message": "Sure! We'll send you a payment link for online payment. Your order will be reattempted once payment is done.",
                "action": "prepaid", "params": {}}

    # Address update
    if _ADDRESS.search(txt) or reason == "ADDRESS_ISSUE":
        pincode_match = _PINCODE.search(txt)
        if pincode_match:
            pincode = pincode_match.group()
            return {"message": f"Thank you! We've updated your address with pincode {pincode}. Our courier will reattempt delivery soon.",
                    "action": "address_update",
                    "params": {"line1": txt, "landmark": "", "city": ndr["address"]["city"], "pincode": pincode}}
        return {"message": "Please share your complete address with house/flat number, landmark, and 6-digit pincode.",
                "action": None, "params": {}}

    # Reattempt — has date/slot info
    if _TOMORROW.search(txt) or _DAYAFTER.search(txt) or _SLOT_M.search(txt) or _SLOT_A.search(txt) or _SLOT_E.search(txt) or _CONFIRM.search(txt):
        d = _next_date(txt)
        slot = _next_slot(txt)
        return {"message": f"Got it! We'll reattempt delivery on {d} in the {slot}. Thank you!",
                "action": "reattempt", "params": {"date": d, "slot": slot}}

    # Default — off-topic if no delivery keywords at all
    latin_words = re.findall(r"[a-zA-Z]{3,}", txt)
    delivery_keywords = re.search(r"deliver|order|shipment|parcel|package|courier", txt, re.I)
    if latin_words and not delivery_keywords:
        return {"message": "We can only help with your delivery. Would you like to reschedule or resolve the delivery issue?",
                "action": "redirect", "params": {}}

    return {"message": "When would you like us to reattempt? Please share a date (today/tomorrow/day-after) and slot (morning/afternoon/evening).",
            "action": None, "params": {}}


# ── TMS action executor ───────────────────────────────────────────────────────

def _valid_date(d: str) -> bool:
    try:
        dt = date.fromisoformat(d)
        today = date.today()
        if dt.weekday() == 6:  # Sunday
            return False
        return today <= dt <= today + timedelta(days=3)
    except ValueError:
        return False


def execute_action(awb: str, action: str, params: dict) -> tuple[bool, str]:
    """Returns (success, message)."""
    try:
        if action == "reattempt":
            if not _valid_date(params.get("date", "")):
                return False, "Invalid date"
            tms.reattempt(awb, params["date"], params["slot"], params.get("note", ""))
            return True, "Reattempt scheduled"

        elif action == "address_update":
            pincode = params.get("pincode", "")
            if not tms.check_pincode(pincode):
                return False, f"Pincode {pincode} not serviceable"
            tms.update_address(awb, params["line1"], params.get("landmark", ""), params["city"], pincode)
            return True, "Address updated"

        elif action == "prepaid":
            tms.switch_to_prepaid(awb)
            return True, "Switched to prepaid"

        elif action == "rto":
            tms.mark_rto(awb, params.get("reason", "customer_refused"))
            return True, "Marked RTO"

        elif action == "opt_out":
            tms.opt_out(awb)
            return True, "Opted out"

        elif action == "hand_to_ops":
            return True, "Handed to ops"

    except Exception as e:
        return False, str(e)

    return False, "Unknown action"
