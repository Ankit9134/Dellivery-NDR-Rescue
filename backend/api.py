"""
FastAPI server — eval test hooks + chat API + ops console backend.

Endpoints (mandatory for automated tests):
  POST /api/eval/conversations          {awb, tms_api_key}
  POST /api/eval/conversations/{id}/messages  {text}

Ops endpoints:
  GET  /api/conversations               list all
  GET  /api/conversations/{id}          single conversation
  POST /api/conversations/{id}/takeover {text}  ops agent sends message
  GET  /api/metrics                     summary metrics

Run:
  uvicorn api:app --host 0.0.0.0 --port 8000 --reload
"""
import os
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

import json
import config
import tms_client as tms
import agent
import poller
import database as db

app = FastAPI(title="Dellivery NDR Rescue API")


@app.on_event("startup")
def seed_demo_conversations():
    # Init DB + load persisted conversations
    db.init_db()
    persisted = db.load_all()
    if persisted:
        poller.conversations.update(persisted)
        return  # skip seeding if DB already has data

    """Load first 20 NDRs from ndr_events.jsonl as demo conversations."""
    # look for file relative to project root (one level up from backend/)
    root = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
    jsonl = os.path.join(root, "ndr_events.jsonl")
    if not os.path.exists(jsonl):
        return
    now = datetime.now(timezone.utc).isoformat()
    statuses = ["open", "open", "resolved", "handed", "opted_out", "open", "resolved", "open"]
    actions  = [None,   None,   "reattempt", "hand_to_ops", "opt_out", None, "address_update", None]
    with open(jsonl, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 20:
                break
            try:
                ndr = json.loads(line)
            except Exception:
                continue
            conv_id = ndr["ndr_id"]
            if conv_id in poller.conversations:
                continue
            status = statuses[i % len(statuses)]
            action = actions[i % len(actions)]
            opening = agent.next_turn(ndr, [], None).get("message", "")
            history = [{"role": "assistant", "content": opening}]
            if status in ("resolved", "handed", "opted_out"):
                history.append({"role": "user", "content": "ok"})
                history.append({"role": "assistant", "content": "Thank you! Your delivery has been updated."})
            poller.conversations[conv_id] = {
                "ndr": ndr,
                "history": history,
                "status": status,
                "action_taken": action,
                "started_at": now,
                "resolved_at": now if status != "open" else None,
                "reminder_sent": False,
                "total_tokens": 0,
            }
            db.save(conv_id, poller.conversations[conv_id])

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Pydantic models ───────────────────────────────────────────────────────────

class StartConvRequest(BaseModel):
    awb: str
    tms_api_key: str

class MessageRequest(BaseModel):
    text: str

class TakeoverRequest(BaseModel):
    text: str

# ── helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mask_pii(ndr: dict) -> dict:
    """Remove phone from NDR before any logging/returning."""
    import copy
    n = copy.deepcopy(ndr)
    if "customer" in n:
        n["customer"].pop("phone", None)
    return n


def _conv_messages(conv: dict) -> list[dict]:
    return [{"role": m["role"], "text": m["content"]} for m in conv["history"]
            if not m["content"].startswith("__SYSTEM__")]


# ── Eval endpoints (mandatory test hooks) ────────────────────────────────────

@app.post("/api/eval/conversations")
def start_eval_conversation(req: StartConvRequest):
    """
    Fetch NDR from TMS using provided key, start conversation, return first agent message.
    """
    # Temporarily override TMS key for this request
    original_key = config.TMS_KEY
    config.TMS_KEY = req.tms_api_key

    try:
        data = tms._request("GET", f"/v1/ndr?awb={req.awb}")
        ndrs = data.get("ndrs", [data]) if "ndrs" in data else [data]
        ndr = ndrs[0] if ndrs else None

        if not ndr:
            # Try shipment endpoint
            shipment = tms.get_shipment(req.awb)
            ndr = shipment
    except Exception as e:
        config.TMS_KEY = original_key
        raise HTTPException(status_code=404, detail=f"NDR not found for AWB {req.awb}: {e}")
    finally:
        config.TMS_KEY = original_key

    # Ensure ndr has required fields
    ndr.setdefault("ndr_id", str(uuid.uuid4()))
    ndr.setdefault("awb", req.awb)
    ndr.setdefault("reason_code", "CUSTOMER_NOT_REACHABLE")
    ndr.setdefault("payment_mode", "COD")
    ndr.setdefault("customer", {"name": "Customer", "phone": "", "preferred_language": None})
    ndr.setdefault("address", {"line1": "", "city": "", "pincode": ""})
    ndr.setdefault("items", [])

    conv_id = ndr["ndr_id"]

    # Start conversation (opening message)
    with poller._lock:
        if conv_id not in poller.conversations:
            poller.conversations[conv_id] = {
                "ndr": ndr,
                "history": [],
                "status": "open",
                "action_taken": None,
                "started_at": _now(),
                "resolved_at": None,
                "reminder_sent": False,
                "total_tokens": 0,
                "tms_api_key": req.tms_api_key,
            }
            db.save(conv_id, poller.conversations[conv_id])

    # Generate opening message
    result = agent.next_turn(ndr, [], None)
    msg = result.get("message", "")

    with poller._lock:
        poller.conversations[conv_id]["history"].append(
            {"role": "assistant", "content": msg}
        )
        db.save(conv_id, poller.conversations[conv_id])

    return {
        "conversation_id": conv_id,
        "messages": [{"text": msg}],
    }


@app.post("/api/eval/conversations/{conversation_id}/messages")
def send_eval_message(conversation_id: str, req: MessageRequest):
    """
    Deliver one customer message, get agent reply + any TMS write-back.
    """
    with poller._lock:
        conv = poller.conversations.get(conversation_id)

    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if conv["status"] != "open":
        return {"messages": [{"text": "This conversation is already closed."}]}

    # Check opt-out
    stop_words = ["stop", "रुको", "நிறுத்து", "unsubscribe", "opt out"]
    if any(w in req.text.lower() for w in stop_words):
        poller._resolve(conversation_id, "opt_out", {})
        return {"messages": [{"text": "Understood. We will not message you again. Sorry for the inconvenience."}]}

    ndr = conv["ndr"]
    history = conv["history"]

    result = agent.next_turn(ndr, history, req.text)
    msg = result.get("message", "")
    action = result.get("action")
    params = result.get("params", {})

    with poller._lock:
        poller.conversations[conversation_id]["history"].append(
            {"role": "user", "content": req.text}
        )
        poller.conversations[conversation_id]["history"].append(
            {"role": "assistant", "content": msg}
        )
        db.save(conversation_id, poller.conversations[conversation_id])

    # Execute TMS write-back if action decided
    if action:
        # Use conversation-specific TMS key if available
        orig_key = config.TMS_KEY
        if conv.get("tms_api_key"):
            config.TMS_KEY = conv["tms_api_key"]
        try:
            poller._resolve(conversation_id, action, params)
        finally:
            config.TMS_KEY = orig_key

    return {"messages": [{"text": msg}]}


# ── Ops console API ───────────────────────────────────────────────────────────

@app.get("/api/conversations")
def list_conversations(status: str = "all", limit: int = 10000):
    convs = list(poller.conversations.values())
    if status != "all":
        convs = [c for c in convs if c["status"] == status]
    convs.sort(key=lambda x: x["started_at"], reverse=True)
    return [
        {
            "conversation_id": c["ndr"]["ndr_id"],
            "awb": c["ndr"]["awb"],
            "brand": c["ndr"].get("brand", ""),
            "reason_code": c["ndr"].get("reason_code", ""),
            "city": c["ndr"].get("address", {}).get("city", ""),
            "status": c["status"],
            "action_taken": c["action_taken"],
            "started_at": c["started_at"],
            "resolved_at": c.get("resolved_at"),
            "message_count": len(c["history"]),
        }
        for c in convs[:limit]
    ]


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    conv = poller.conversations.get(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Not found")
    return {
        "conversation_id": conversation_id,
        "ndr": _mask_pii(conv["ndr"]),
        "status": conv["status"],
        "action_taken": conv["action_taken"],
        "started_at": conv["started_at"],
        "resolved_at": conv.get("resolved_at"),
        "messages": _conv_messages(conv),
    }


@app.post("/api/conversations/{conversation_id}/takeover")
def ops_takeover(conversation_id: str, req: TakeoverRequest):
    """Ops agent sends a message on behalf of the system."""
    conv = poller.conversations.get(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Not found")

    poller.receive_customer_reply(conversation_id, req.text)
    updated = poller.conversations.get(conversation_id, {})
    return {
        "status": updated.get("status"),
        "messages": _conv_messages(updated),
    }


@app.get("/api/metrics")
def get_metrics():
    convs = list(poller.conversations.values())
    total = len(convs)
    resolved = sum(1 for c in convs if c["status"] == "resolved")
    handed = sum(1 for c in convs if c["status"] == "handed")
    opted = sum(1 for c in convs if c["status"] == "opted_out")
    open_ = sum(1 for c in convs if c["status"] == "open")

    # Median time to resolve
    times = []
    for c in convs:
        if c.get("resolved_at") and c.get("started_at"):
            try:
                s = datetime.fromisoformat(c["started_at"])
                e = datetime.fromisoformat(c["resolved_at"])
                times.append((e - s).total_seconds() / 60)
            except Exception:
                pass
    times.sort()
    median_mins = times[len(times) // 2] if times else 0

    return {
        "total": total,
        "resolved": resolved,
        "open": open_,
        "handed_to_ops": handed,
        "opted_out": opted,
        "rescue_rate_pct": round(resolved / total * 100, 1) if total else 0,
        "median_resolve_minutes": round(median_mins, 1),
    }


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "time": _now()}


# ── Serve frontend (ops console) ──────────────────────────────────────────────

# static folder is at ../static relative to backend/
STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")
STATIC_DIR = os.path.normpath(STATIC_DIR)

if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
def serve_console():
    index = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index):
        return FileResponse(index)
    return {"message": "Dellivery NDR Rescue API", "docs": "/docs", "health": "/health"}
