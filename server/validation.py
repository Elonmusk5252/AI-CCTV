import base64
import hashlib
import hmac
import json
from datetime import date
from typing import Any, Dict, Optional

EXPIRES_FORMAT = "%Y-%m-%d"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def sign_key(owner: str, expires_on: date, device_id: str, secret: str) -> str:
    """Creates a key in the same HMAC-signed format the desktop app expects."""
    payload_text = json.dumps(
        {"owner": owner, "expires_on": expires_on.isoformat(), "device_id": device_id}
    )
    payload = _b64url_encode(payload_text.encode("utf-8"))
    signature = hmac.new(
        secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{payload}.{signature}"


def _read_payload(key: str, secret: str) -> Optional[Dict[str, Any]]:
    if not key or "." not in key:
        return None
    payload, signature = key.rsplit(".", 1)
    expected = hmac.new(
        secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return None
    try:
        return json.loads(_b64url_decode(payload).decode("utf-8"))
    except (KeyError, ValueError, TypeError):
        return None


def evaluate_license(
    record: Optional[Dict[str, Any]],
    key: str,
    device_id: str,
    secret: str,
    grace_days: int,
    today: date,
) -> Dict[str, Any]:
    """Decides license validity from the account-database record.

    The desktop app treats this verdict as authoritative. Returns a dict that
    maps directly onto the API response.
    """
    if _read_payload(key, secret) is None:
        return {"valid": False, "reason": "License key is not valid"}
    if record is None:
        return {"valid": False, "reason": "License not found in account database"}

    status = str(record.get("status", "active"))
    if status != "active":
        return {"valid": False, "reason": "License is not active"}

    bound_device = str(record.get("device_id", "") or "")
    if bound_device and bound_device != device_id:
        return {"valid": False, "reason": "License key is bound to another device"}

    expires_raw = record.get("expires_on")
    try:
        expires_on = date.fromisoformat(str(expires_raw))
    except (TypeError, ValueError):
        return {"valid": False, "reason": "License record has no valid expiry"}

    days_left = (expires_on - today).days
    if days_left >= 0:
        return {
            "valid": True,
            "owner": str(record.get("owner", "")),
            "expires_on": expires_on.isoformat(),
            "days_left": days_left,
            "within_grace": False,
        }

    within_grace = days_left >= -grace_days
    return {
        "valid": within_grace,
        "reason": "License expired - grace period active" if within_grace else "License expired",
        "owner": str(record.get("owner", "")),
        "expires_on": expires_on.isoformat(),
        "days_left": days_left,
        "within_grace": within_grace,
    }
