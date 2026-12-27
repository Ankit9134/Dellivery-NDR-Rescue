# Discovery Note — Dellivery NDR Rescue Pilot

**Author:** FDE placement, Day 1  
**Date:** 2025  
**Version:** 1.1

---

## 1. Users and Today's Process

**Users:**
- **NDR desk agents (40 people, Gurugram):** Work from a spreadsheet. Call customers after courier marks shipment for return. Reach ~35% of customers, usually too late.
- **Brands (2,000 D2C):** Pay ₹150–200 per RTO in two-way freight. High RTO rates cause churn.
- **Customers:** Receive no proactive outreach. Miss delivery, get no easy way to reschedule.

**Today's flow:**
1. Courier fails delivery → marks NDR in TMS
2. TMS exports to spreadsheet (delay: hours)
3. Desk agent calls customer manually
4. If reached: agent updates TMS by hand
5. If not reached: shipment goes to RTO queue next day

**Pain points identified in kick-off:**
- 30–60 min lag before customer is contacted
- Only 35% contact rate via phone
- Manual TMS updates → errors, double-bookings
- No language support (agents speak Hindi; Tamil customers underserved)
- No audit trail per shipment

---

## 2. Success Metrics

| Metric | Baseline | Pilot Target |
|--------|----------|--------------|
| RTO rate (pilot brands) | 31% | < 24% |
| Re-attempt success rate | ~35% | > 70% |
| Median time to first contact | ~2 hours | < 30 minutes |
| Customer contact rate | 35% | > 80% |
| Cost per rescued shipment | unknown | < ₹10 |

---

## 3. Scope

**In scope:**
- Automated chat outreach within 30 min of NDR event
- Multilingual agent: English, Hindi, Hinglish, Tamil
- Outcomes: reschedule slot, address correction (with pincode validation), COD→prepaid switch, RTO confirmation, opt-out
- TMS write-back for all outcomes (idempotent)
- Ops console: live view, human takeover, metrics
- One reminder if customer doesn't reply
- PII masking in all LLM/log pipelines
- Eval harness on 300 sample conversations

**Out of scope (this pilot):**
- WhatsApp Business API (using web chat mock; Twilio/Telegram optional)
- Refunds, discounts, or any financial promises
- Outbound IVR / voice calls (bonus only)
- Multi-attempt retry beyond Day+3
- Brand-specific tone config (noted for v2)

---

## 4. Risks

| Risk | Likelihood | Mitigation |
|------|-----------|------------|
| TMS 500s / rate limits | High (confirmed in kick-off) | Retry with exponential backoff; Idempotency-Key on all writes |
| Double-booking courier slot | Medium | Idempotency-Key; check existing reattempt before writing |
| PII leak to LLM | Medium | Strip phone/address before prompt; use rule-based agent (no LLM required) |
| Customer abusive / off-topic | High | Detect and close politely; no escalation, no argument |
| Pincode not serviceable | Medium | Validate via `/v1/pincodes/{pincode}` before address write |
| Sunday / invalid date booking | Low | Date validation enforced in agent |
| STOP opt-out not honoured | Low | Immediate opt-out call + conversation closed |
| Tamil encoding issues | Medium | Byte-fingerprint matching for known encoded strings |
