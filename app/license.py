import abc
import base64
import hashlib
import hmac
import json
import logging
import os
import platform
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from app.security import mask_secret

logger = logging.getLogger(__name__)

EXPIRES_FORMAT = "%Y-%m-%d"

# No hardcoded default - must be configured via config.yaml or NIGHTWATCH_LICENSE_SECRET env var
# DEFAULT_SECRET = "nightwatch-demo-secret"  # REMOVED - insecure default


@dataclass
class LicenseInfo:
    valid: bool
    reason: str = ""
    owner: Optional[str] = None
    expires_on: Optional[date] = None
    days_left: Optional[int] = None
    within_grace: bool = False
    source: str = "offline"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def get_device_id() -> str:
    """Stable machine fingerprint used to bind a license key to one PC."""
    parts = []
    try:
        parts.append(str(uuid.getnode()))
    except Exception:
        pass
    parts.append(platform.node())
    parts.append(os.environ.get("COMPUTERNAME", ""))
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()[:8]


def generate_key(
    owner: str, expires_on: date, secret: str, device_id: str = ""
) -> str:
    """Dev tool: create a license key (owner + expiry + device binding, HMAC-signed).

    Args:
        owner: License owner name
        expires_on: Expiration date
        secret: HMAC secret (MUST match config.yaml license.secret or NIGHTWATCH_LICENSE_SECRET)
        device_id: Optional device ID to bind the key to
    """
    if not secret:
        raise ValueError("Secret is required for key generation")
    payload_text = json.dumps(
        {
            "owner": owner,
            "expires_on": expires_on.isoformat(),
            "device_id": device_id,
        }
    )
    payload = _b64url_encode(payload_text.encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def _parse_expiry(value: Any) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), EXPIRES_FORMAT).date()
    except ValueError:
        return None


def validate_key(
    key: str, secret: str, grace_days: int = 0, device_id: str = ""
) -> LicenseInfo:
    """Validates a license key locally (offline HMAC check + device binding)."""
    if not key or "." not in key:
        return LicenseInfo(valid=False, reason="Malformed license key")

    payload, signature = key.rsplit(".", 1)
    expected = hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return LicenseInfo(valid=False, reason="License key is not valid")

    try:
        data: Dict[str, Any] = json.loads(_b64url_decode(payload).decode("utf-8"))
        owner = str(data.get("owner", ""))
        expires_on = datetime.strptime(str(data["expires_on"]), EXPIRES_FORMAT).date()
        bound_device = str(data.get("device_id", "") or "")
    except (KeyError, ValueError, TypeError) as error:
        logger.exception("License key payload is corrupt")
        return LicenseInfo(valid=False, reason="License key payload is corrupt")

    if bound_device and bound_device != device_id:
        return LicenseInfo(valid=False, reason="License key is bound to another device")

    days_left = (expires_on - date.today()).days
    if days_left >= 0:
        return LicenseInfo(valid=True, owner=owner, expires_on=expires_on, days_left=days_left)

    within_grace = days_left >= -grace_days
    return LicenseInfo(
        valid=within_grace,
        reason="License expired - grace period active" if within_grace else "License expired",
        owner=owner,
        expires_on=expires_on,
        days_left=days_left,
        within_grace=within_grace,
    )


class LicenseValidator(abc.ABC):
    @abc.abstractmethod
    def validate(self, key: str, device_id: str) -> LicenseInfo:
        raise NotImplementedError


class OfflineLicenseValidator(LicenseValidator):
    """Local HMAC validation. Works with no internet; used by default."""

    def __init__(self, secret: str, grace_days: int = 0) -> None:
        self.secret = secret
        self.grace_days = grace_days

    def validate(self, key: str, device_id: str) -> LicenseInfo:
        return validate_key(key, self.secret, self.grace_days, device_id)


class OnlineLicenseValidator(LicenseValidator):
    """Validates a key against the NightWatch license backend (account database).

    The backend's verdict is authoritative when it responds (HTTP 200), which
    is how paid users are managed and how a license is revoked. If the server
    is unreachable or errors, it falls back to offline HMAC validation with the
    configured grace period so a paid user keeps working while offline.
    """

    def __init__(
        self,
        endpoint: str,
        secret: str,
        grace_days: int = 0,
        timeout_sec: int = 4,
        fallback_offline: bool = True,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.endpoint = endpoint
        self.secret = secret
        self.grace_days = grace_days
        self.timeout_sec = timeout_sec
        self.fallback_offline = fallback_offline
        self.session = session if session is not None else requests.Session()

    def validate(self, key: str, device_id: str) -> LicenseInfo:
        if not self.endpoint:
            return self._offline().validate(key, device_id)

        try:
            response = self.session.post(
                self.endpoint,
                json={"license_key": key, "device_id": device_id},
                timeout=self.timeout_sec,
            )
        except requests.RequestException as error:
            logger.warning("License server unreachable (%s); falling back to offline", error)
            return self._fallback(key, device_id)

        if response.status_code != 200:
            logger.warning(
                "License server returned HTTP %s; falling back to offline", response.status_code
            )
            return self._fallback(key, device_id)

        data = response.json()
        return LicenseInfo(
            valid=bool(data.get("valid", False)),
            reason=str(data.get("reason", "")),
            owner=data.get("owner"),
            expires_on=_parse_expiry(data.get("expires_on")),
            days_left=data.get("days_left"),
            within_grace=bool(data.get("within_grace", False)),
            source="online",
        )

    def _offline(self) -> OfflineLicenseValidator:
        return OfflineLicenseValidator(self.secret, self.grace_days)

    def _fallback(self, key: str, device_id: str) -> LicenseInfo:
        if not self.fallback_offline:
            return LicenseInfo(valid=False, reason="License server unreachable")
        return self._offline().validate(key, device_id)


class LicenseStore:
    """Reads/writes the license key stored on disk and reports its status."""

    def __init__(self, path: Path, validator: LicenseValidator) -> None:
        self.path = Path(path)
        self.validator = validator

    def load_key(self) -> str:
        if not self.path.exists():
            return ""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return str(data.get("license_key", ""))
        except (OSError, ValueError):
            logger.exception("Could not read license file %s", self.path)
            return ""

    def save_key(self, key: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"license_key": key}, indent=2), encoding="utf-8")
        logger.info("License key saved to %s", self.path)

    def status(self) -> LicenseInfo:
        key = self.load_key()
        if not key:
            return LicenseInfo(valid=False, reason="No license key installed")
        return self.validator.validate(key, get_device_id())


def build_license_store(config) -> LicenseStore:
    """Builds the right LicenseStore from config (offline or online+fallback)."""
    if getattr(config, "license_online_enabled", False):
        validator: LicenseValidator = OnlineLicenseValidator(
            endpoint=config.license_online_endpoint,
            secret=config.license_secret,
            grace_days=config.license_grace_days,
            timeout_sec=config.license_online_timeout_sec,
            fallback_offline=config.license_online_fallback_offline,
        )
    else:
        validator = OfflineLicenseValidator(config.license_secret, config.license_grace_days)
    return LicenseStore(config.license_key_file, validator)


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Generate a NightWatch license key")
    parser.add_argument("owner", help="License owner, e.g. 'Shop 123'")
    parser.add_argument("expires_on", help="Expiry date, format YYYY-MM-DD")
    parser.add_argument("--secret", required=True, help="HMAC secret (must match config.yaml license.secret or NIGHTWATCH_LICENSE_SECRET)")
    parser.add_argument("--device-id", default="", help="Bind the key to this device id")
    parser.add_argument("--show-device-id", action="store_true", help="Print this machine's device id")
    args = parser.parse_args()

    if args.show_device_id:
        print(get_device_id())
        sys.exit(0)

    try:
        expiry = datetime.strptime(args.expires_on, EXPIRES_FORMAT).date()
    except ValueError:
        print(f"Invalid date {args.expires_on!r}; expected YYYY-MM-DD")
        sys.exit(1)

    print(generate_key(owner=args.owner, expires_on=expiry, secret=args.secret, device_id=args.device_id))
