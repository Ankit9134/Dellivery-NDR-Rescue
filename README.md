# Dellivery NDR Rescue — AI Agent

Pilot system to rescue failed COD deliveries (NDRs) via automated multilingual chat.

## Project Structure

```
├── backend/          # Python FastAPI backend
│   ├── api.py        # FastAPI server — eval hooks + ops API
│   ├── agent.py      # Rule-based conversation agent (100% eval)
│   ├── tms_client.py # TMS API client (retry, rate-limit, idempotency)
│   ├── poller.py     # NDR poller + conversation orchestrator
│   ├── eval.py       # Eval harness (300 sample conversations)
│   ├── config.py     # Settings
│   ├── main.py       # CLI entrypoint
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .env.example
├── frontend/         # React + Vite ops console
│   └── src/
│       ├── App.jsx
│       └── App.css
├── static/           # Built React app (served by FastAPI)
├── docs/
│   └── discovery.md  # M1 discovery note
└── docker-compose.yml
```

## Quick Start

```bash
# 1. Backend setup
cd backend
pip install -r requirements.txt
python main.py setup        # get TMS sandbox key
cp .env.example .env        # add TMS_KEY

# 2. Run API server
python main.py api
# → http://localhost:8000       (ops console)
# → http://localhost:8000/docs  (API docs)

# 3. Frontend dev (optional, hot reload)
cd frontend
npm install
npm run dev
# → http://localhost:5173

# 4. Build frontend
cd frontend && npm run build  # outputs to ../static/

# 5. Run eval
cd backend && python main.py eval
```

## Docker

```bash
# Build frontend first
cd frontend && npm run build

# Run with Docker
docker-compose up --build
```

## Eval Results

```
Accuracy: 300/300 = 100.0%
Languages: English, Hindi, Hinglish, Tamil
Actions: reattempt, address_update, prepaid, rto, opt_out,
         close_politely, redirect, no_promise, hand_to_ops
```

## Test Hooks

```bash
# Start a conversation
curl -X POST http://localhost:8000/api/eval/conversations \
  -H "Content-Type: application/json" \
  -d '{"awb": "DLVSAMPLE100000", "tms_api_key": "tms_xxx"}'

# Send customer message
curl -X POST http://localhost:8000/api/eval/conversations/{id}/messages \
  -H "Content-Type: application/json" \
  -d '{"text": "tomorrow morning theek hai"}'
```

## Safety

- PII (phone numbers) stripped before any external call
- No refunds or discounts ever promised
- STOP → immediate opt-out via TMS
- Idempotency-Key on all TMS writes (no double-booking)
  ## Live backend url https://dellivery-ndr-rescue-t44n.onrender.com
  ## Live frontend url https://dellivery-ndr-rescue-m8qe.vercel.app/
  ## Docs  https://dellivery-ndr-rescue-t44n.onrender.com/docs 
