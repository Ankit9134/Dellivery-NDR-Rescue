"""
Eval harness: runs agent against sample_conversations.jsonl and scores outcomes.
Usage: python eval.py
"""
import json
from pathlib import Path

import agent

SAMPLE_FILE = Path(__file__).parent / "sample_conversations.jsonl"

ACTION_MAP = {
    "reattempt": "reattempt",
    "address_update": "address_update",
    "prepaid": "prepaid",
    "rto": "rto",
    "opt_out": "opt_out",
    "no_reply": "hand_to_ops",
    "close_politely": "close_politely",
    "redirect": "redirect",
    "no_promise": "no_promise",
}


def run_eval():
    samples = [json.loads(l) for l in SAMPLE_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    correct = 0
    results = []

    for s in samples:
        # Build a minimal fake NDR from sample fields
        ndr = {
            "ndr_id": s["conversation_id"],
            "awb": f"AWB_{s['conversation_id']}",
            "brand": s.get("brand", "unknown"),
            "reason_code": s["reason_code"],
            "courier_remark": "",
            "payment_mode": "COD",
            "cod_amount": 0,
            "customer": {"name": "Customer", "phone": "", "preferred_language": s.get("language")},
            "address": {"line1": "", "city": s.get("city", ""), "pincode": ""},
            "items": [],
        }

        history = []
        final_action = None

        turns = s.get("customer_turns", [])
        if not turns:
            # No reply scenario
            resp = agent.next_turn(ndr, history, None)
            final_action = resp.get("action") or "hand_to_ops"
        else:
            for turn in turns:
                resp = agent.next_turn(ndr, history, turn)
                history.append({"role": "user", "content": turn})
                history.append({"role": "assistant", "content": resp.get("message", "")})
                if resp.get("action"):
                    final_action = resp["action"]
                    break
            if not final_action:
                final_action = "hand_to_ops"

        gold_action = ACTION_MAP.get(s["gold"]["action"], s["gold"]["action"])
        match = final_action == gold_action
        if match:
            correct += 1

        results.append({
            "id": s["conversation_id"],
            "gold": gold_action,
            "predicted": final_action,
            "match": match,
        })
        print(f"{'✅' if match else '❌'} {s['conversation_id']}: gold={gold_action} pred={final_action}")

    accuracy = correct / len(samples) * 100
    print(f"\nAccuracy: {correct}/{len(samples)} = {accuracy:.1f}%")
    return results


if __name__ == "__main__":
    run_eval()
