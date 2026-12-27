"""TMS sandbox client — rate-limited, idempotent, retry on 5xx."""
import time
import uuid
import threading
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception

import config

_lock = threading.Lock()
_calls: list[float] = []
RATE_LIMIT = 28  # stay under 30/min


def _throttle():
    with _lock:
        now = time.monotonic()
        _calls[:] = [t for t in _calls if now - t < 60]
        if len(_calls) >= RATE_LIMIT:
            time.sleep(60 - (now - _calls[0]) + 0.1)
        _calls.append(time.monotonic())


def _is_5xx(exc: BaseException) -> bool:
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500


@retry(stop=stop_after_attempt(4), wait=wait_exponential(min=1, max=8), retry=retry_if_exception(_is_5xx))
def _request(method: str, path: str, *, idempotent=False, **kwargs) -> dict:
    _throttle()
    headers = {"Authorization": f"Bearer {config.TMS_KEY}"}
    if idempotent:
        headers["Idempotency-Key"] = str(uuid.uuid4())
    r = httpx.request(method, f"{config.TMS_BASE}{path}", headers=headers, timeout=15, **kwargs)
    if r.status_code == 429:
        retry_after = int(r.headers.get("Retry-After", 5))
        time.sleep(retry_after)
        return _request(method, path, idempotent=idempotent, **kwargs)
    r.raise_for_status()
    return r.json() if r.content else {}


# ── read ──────────────────────────────────────────────────────────────────────

def list_ndrs(status="open", page=1) -> dict:
    return _request("GET", f"/v1/ndr?status={status}&page={page}&per_page=50")


def get_shipment(awb: str) -> dict:
    return _request("GET", f"/v1/shipments/{awb}")


def check_pincode(pincode: str) -> bool:
    try:
        r = _request("GET", f"/v1/pincodes/{pincode}")
        return r.get("serviceable", False)
    except httpx.HTTPStatusError:
        return False


# ── write (all idempotent) ────────────────────────────────────────────────────

def reattempt(awb: str, date: str, slot: str, note: str = "") -> dict:
    return _request("POST", f"/v1/shipments/{awb}/reattempt",
                    idempotent=True, json={"date": date, "slot": slot, "note": note})


def update_address(awb: str, line1: str, landmark: str, city: str, pincode: str) -> dict:
    return _request("POST", f"/v1/shipments/{awb}/address",
                    idempotent=True, json={"line1": line1, "landmark": landmark,
                                           "city": city, "pincode": pincode})


def switch_to_prepaid(awb: str) -> dict:
    return _request("POST", f"/v1/shipments/{awb}/payment-mode",
                    idempotent=True, json={"mode": "prepaid"})


def mark_rto(awb: str, reason: str) -> dict:
    return _request("POST", f"/v1/shipments/{awb}/rto",
                    idempotent=True, json={"reason": reason})


def opt_out(awb: str) -> dict:
    return _request("POST", f"/v1/shipments/{awb}/opt-out", idempotent=True)


def create_tenant(name: str) -> dict:
    """One-time: get a sandbox key."""
    r = httpx.post(f"{config.TMS_BASE}/v1/sandbox/tenants", json={"name": name}, timeout=15)
    r.raise_for_status()
    return r.json()
