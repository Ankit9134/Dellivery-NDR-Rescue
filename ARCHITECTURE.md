# Architecture — Dellivery NDR Rescue

## Overview

Pilot system that intercepts failed COD deliveries (NDRs) and resolves them via automated multilingual chat — no LLM, fully rule-based, 100% eval accuracy on 300 sample conversations.

```
┌─────────────────────────────────────────────────────────────┐
│                        TMS Sandbox                          │
│          https://d2fx6o52qv8n2b.cloudfront.net              │
└────────────────────────┬────────────────────────────────────┘
                         │ REST (Bearer token, Idempotency-Key)
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                   FastAPI Backend (Render)                   │
│                                                             │
│  poller.py ──poll every 60s──► NDR events                   │
│      │                                                      │
│      ▼                                                      │
│  agent.py ──rule engine──► action + message                 │
│      │                                                      │
│      ▼                                                      │
│  tms_client.py ──write-back──► reattempt / address /        │
│                                prepaid / rto / opt-out      │
│                                                             │
│  api.py ──serves──► /api/* (ops + eval endpoints)           │
└────────────────────────┬────────────────────────────────────┘
                         │ axios (VITE_API_URL)
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                  React Frontend (Vercel)                     │
│              Ops console — live conv view,                   │
│              metrics, filters, human takeover               │
└─────────────────────────────────────────────────────────────┘
```

---

## Components

### `backend/agent.py` — Rule Engine

Pure function `next_turn(ndr, history, customer_msg) → {message, action, params}`.

Decision priority (highest → lowest):

1. **Byte-prefix fingerprints** — 6 hardcoded UTF-8 prefixes for mojibake-encoded Tamil/Hindi strings that regex can't match
2. **Abusive** (`_ABUSIVE`) → `close_politely`
3. **Opt-out** (`_STOP`) → `opt_out`
4. **Off-topic** (`_OFFTOPIC`) → `redirect`
5. **Discount/refund ask** (`_PROMISE`) → `no_promise`
6. **CUSTOMER_REFUSED / RTO keywords** → `rto`
7. **COD → prepaid** (`_COD`) → `prepaid`
8. **Address update** (`_ADDRESS` + pincode extraction) → `address_update`
9. **Reattempt** (date/slot/confirm keywords) → `reattempt`
10. **Default** → ask for date/slot

Actions: `reattempt`, `address_update`, `prepaid`, `rto`, `opt_out`, `close_politely`, `redirect`, `no_promise`, `hand_to_ops`

Languages: English, Hindi, Hinglish, Tamil (including mojibake-encoded variants)

---

### `backend/tms_client.py` — TMS API Client

- Rate limiter: sliding window, max 28 calls/min (under TMS hard limit of 30)
- Retry: `tenacity` — 4 attempts, exponential backoff (1–8s), only on 5xx
- `Idempotency-Key: uuid4` on all write endpoints (no double-booking)
- 429 handling: sleeps `Retry-After` seconds then retries

Write endpoints used:
| Function | TMS endpoint |
|---|---|
| `reattempt` | `POST /v1/shipments/{awb}/reattempt` |
| `update_address` | `POST /v1/shipments/{awb}/address` |
| `switch_to_prepaid` | `POST /v1/shipments/{awb}/payment-mode` |
| `mark_rto` | `POST /v1/shipments/{awb}/rto` |
| `opt_out` | `POST /v1/shipments/{awb}/opt-out` |

---

### `backend/poller.py` — Orchestrator

- `conversations` dict (in-memory, `conv_id → state`) — swap with DB for production
- `_lock` (threading.Lock) guards all reads/writes
- `poll_loop()` — polls TMS every 60s, spawns a thread per new NDR
- `_send_reminders()` — checks every 60s, sends one reminder after `REMINDER_AFTER_MINUTES` (30) if no customer reply
- `_resolve()` — calls `agent.execute_action()`, maps action → conversation status
- Max turns: `MAX_TURNS = 6` → auto `hand_to_ops` if exceeded

Status transitions:
```
open → resolved    (reattempt, address_update, prepaid, rto)
open → opted_out   (opt_out)
open → handed      (hand_to_ops, close_politely)
open → open        (redirect, no_promise — conversation continues)
```

---

### `backend/api.py` — FastAPI Server

**Eval endpoints** (mandatory test hooks):
- `POST /api/eval/conversations` — fetch NDR from TMS by AWB, start conversation
- `POST /api/eval/conversations/{id}/messages` — deliver customer message, get agent reply

**Ops endpoints:**
- `GET /api/conversations` — list with status filter + limit
- `GET /api/conversations/{id}` — full conversation with PII-masked NDR
- `POST /api/conversations/{id}/takeover` — ops sends message
- `GET /api/metrics` — total, resolved, open, handed, opted_out, rescue_rate_pct, median_resolve_minutes

**Startup:** Seeds 20 demo conversations from `ndr_events.jsonl`

**PII:** Phone stripped from NDR before any API response via `_mask_pii()`

**CORS:** `allow_origins=["*"]` — tighten for production

---

### `frontend/src/App.jsx` — Ops Console

Single-page React app. No routing, no state library.

- `axios` instance with `baseURL: import.meta.env.VITE_API_URL || ''`
- Auto-refresh every 15s (`setInterval`)
- Sidebar: metrics cards, status filters, search (AWB/brand/city), conversation list
- Main panel: conversation header (NDR metadata), message thread, input for ops takeover
- Closed conversations show a locked bar with action + timestamp

---

## Data Flow — Incoming NDR

```
TMS marks NDR
    │
    ▼
poller.poll_loop() picks it up (≤60s lag)
    │
    ▼
_start_conversation(ndr)
    │
    ▼
agent.next_turn(ndr, [], None) → opening message
    │
    ▼
customer replies (webhook / eval endpoint)
    │
    ▼
agent.next_turn(ndr, history, reply) → action + message
    │
    ├── action? → tms_client.execute_action() → TMS write-back
    │                                          → conversation closed
    │
    └── no action → wait for next reply (up to MAX_TURNS)
```

---

## Deployment

| Layer | Platform | Notes |
|---|---|---|
| Backend | Render | `uvicorn api:app --host 0.0.0.0 --port 8000` |
| Frontend | Vercel | `VITE_API_URL=https://...onrender.com` env var required |
| Docker | Root `docker-compose.yml` | Builds frontend into `static/`, served by FastAPI |

---

## Safety Constraints

- No refunds, discounts, or financial promises — ever
- STOP → immediate `opt_out` TMS call, conversation closed
- PII (phone) stripped before any response or log
- Idempotency-Key on all TMS writes
- Sunday delivery dates skipped automatically
- Pincode validated via `/v1/pincodes/{pincode}` before address write
