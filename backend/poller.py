"""
NDR poller + conversation orchestrator.
Stores state in memory (dict). For production, swap with a DB.
"""
import time
import threading
from datetime import datetime, timezone

import config
import tms_client as tms
import agent
import database as db

# conv_id -> {ndr, history, status, resolved_at, action_taken, cost_tokens}
conversations: dict[str, dict] = {}
_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _start_conversation(ndr: dict):
    conv_id = ndr["ndr_id"]
    with _lock:
        if conv_id in conversations:
            return
        data = {
            "ndr": ndr,
            "history": [],
            "status": "open",
            "action_taken": None,
            "started_at": _now_iso(),
            "resolved_at": None,
            "reminder_sent": False,
            "total_tokens": 0,
        }
        conversations[conv_id] = data
        db.save(conv_id, data)
    _drive_conversation(conv_id, customer_msg=None)


def _drive_conversation(conv_id: str, customer_msg: str | None):
    with _lock:
        conv = conversations.get(conv_id)
        if not conv or conv["status"] != "open":
            return
        ndr = conv["ndr"]
        history = conv["history"]

    if len(history) >= config.MAX_TURNS * 2:
        _resolve(conv_id, "hand_to_ops", {})
        return

    result = agent.next_turn(ndr, history, customer_msg)
    msg = result.get("message", "")
    action = result.get("action")
    params = result.get("params", {})

    with _lock:
        if customer_msg is not None:
            conversations[conv_id]["history"].append({"role": "user", "content": customer_msg})
        conversations[conv_id]["history"].append({"role": "assistant", "content": msg})
        db.save(conv_id, conversations[conv_id])

    print(f"[{conv_id}] Agent: {msg}")

    if action:
        _resolve(conv_id, action, params)


def _resolve(conv_id: str, action: str, params: dict):
    with _lock:
        conv = conversations.get(conv_id)
        if not conv:
            return
        awb = conv["ndr"]["awb"]

    success, detail = agent.execute_action(awb, action, params)
    status_map = {
        "reattempt": "resolved", "address_update": "resolved",
        "prepaid": "resolved", "rto": "resolved",
        "opt_out": "opted_out", "hand_to_ops": "handed",
        "close_politely": "handed", "redirect": "open", "no_promise": "open",
    }
    with _lock:
        conversations[conv_id]["status"] = status_map.get(action, "handed")
        conversations[conv_id]["action_taken"] = action
        conversations[conv_id]["resolved_at"] = _now_iso()
        db.save(conv_id, conversations[conv_id])

    print(f"[{conv_id}] Action={action} success={success} detail={detail}")


def receive_customer_reply(conv_id: str, text: str):
    """Called when a customer message arrives (webhook / polling simulation)."""
    text_lower = text.lower()
    stop_words = ["stop", "रुको", "நிறுத்து", "unsubscribe", "opt out"]
    if any(w in text_lower for w in stop_words):
        _resolve(conv_id, "opt_out", {})
        return
    _drive_conversation(conv_id, customer_msg=text)


def _send_reminders():
    """Send one reminder to conversations with no customer reply after REMINDER_AFTER_MINUTES."""
    while True:
        time.sleep(60)
        now = datetime.now(timezone.utc)
        with _lock:
            items = list(conversations.items())
        for conv_id, conv in items:
            if conv["status"] != "open" or conv["reminder_sent"]:
                continue
            started = datetime.fromisoformat(conv["started_at"])
            elapsed = (now - started).total_seconds() / 60
            has_customer_reply = any(m["role"] == "user" for m in conv["history"]
                                     if not m["content"].startswith("__SYSTEM__"))
            if elapsed >= config.REMINDER_AFTER_MINUTES and not has_customer_reply:
                with _lock:
                    conversations[conv_id]["reminder_sent"] = True
                _drive_conversation(conv_id, customer_msg=None)  # reminder turn


def poll_loop():
    """Continuously poll TMS for new open NDRs."""
    seen: set[str] = set()
    while True:
        page = 1
        while True:
            try:
                data = tms.list_ndrs(status="open", page=page)
            except Exception as e:
                print(f"Poll error: {e}")
                break
            for ndr in data.get("ndrs", []):
                if ndr["ndr_id"] not in seen:
                    seen.add(ndr["ndr_id"])
                    threading.Thread(target=_start_conversation, args=(ndr,), daemon=True).start()
            if not data.get("next_page"):
                break
            page += 1
        time.sleep(60)


def start():
    threading.Thread(target=poll_loop, daemon=True).start()
    threading.Thread(target=_send_reminders, daemon=True).start()
    print("Poller started.")
