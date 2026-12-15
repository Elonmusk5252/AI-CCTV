import unittest
from datetime import date, timedelta
from types import SimpleNamespace

import requests

from app.license import (
    LicenseInfo,
    LicenseStore,
    OfflineLicenseValidator,
    OnlineLicenseValidator,
    build_license_store,
    generate_key,
    get_device_id,
    validate_key,
)

SECRET = "test-secret"


class LicenseKeyTests(unittest.TestCase):
    def test_valid_key(self) -> None:
        expires = date.today() + timedelta(days=30)
        key = generate_key("Shop A", expires, SECRET)
        info = validate_key(key, SECRET)
        self.assertTrue(info.valid)
        self.assertEqual(info.owner, "Shop A")
        self.assertEqual(info.expires_on, expires)
        self.assertEqual(info.days_left, 30)

    def test_tampered_key(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET)
        tampered = key[:-1] + ("0" if key[-1] != "0" else "1")
        self.assertFalse(validate_key(tampered, SECRET).valid)

    def test_wrong_secret(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET)
        self.assertFalse(validate_key(key, "other-secret").valid)

    def test_expired_no_grace(self) -> None:
        key = generate_key("Shop A", date.today() - timedelta(days=1), SECRET)
        info = validate_key(key, SECRET)
        self.assertFalse(info.valid)
        self.assertFalse(info.within_grace)

    def test_expired_within_grace(self) -> None:
        key = generate_key("Shop A", date.today() - timedelta(days=5), SECRET)
        info = validate_key(key, SECRET, grace_days=7)
        self.assertTrue(info.valid)
        self.assertTrue(info.within_grace)

    def test_malformed_key(self) -> None:
        self.assertFalse(validate_key("", SECRET).valid)
        self.assertFalse(validate_key("garbage", SECRET).valid)


class DeviceBindingTests(unittest.TestCase):
    def test_device_id_is_stable_and_short(self) -> None:
        first = get_device_id()
        second = get_device_id()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 8)
        self.assertTrue(first.isalnum())

    def test_key_bound_to_other_device_rejected(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET, device_id="AAA11111")
        info = validate_key(key, SECRET, device_id="BBB22222")
        self.assertFalse(info.valid)
        self.assertIn("another device", info.reason)

    def test_key_bound_to_matching_device_accepted(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET, device_id="AAA11111")
        info = validate_key(key, SECRET, device_id="AAA11111")
        self.assertTrue(info.valid)

    def test_legacy_key_without_device_still_works(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET)
        self.assertTrue(validate_key(key, SECRET, device_id="AAA11111").valid)


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _FakeSession:
    def __init__(self, result: object) -> None:
        self.result = result
        self.posts = []

    def post(self, endpoint: str, json: dict, timeout: int) -> object:
        self.posts.append((endpoint, json, timeout))
        if callable(self.result):
            return self.result()
        return self.result


class OnlineValidatorTests(unittest.TestCase):
    def test_server_verdict_valid(self) -> None:
        session = _FakeSession(
            _FakeResponse(
                200,
                {
                    "valid": True,
                    "owner": "Shop A",
                    "expires_on": "2026-12-31",
                    "days_left": 147,
                    "within_grace": False,
                },
            )
        )
        validator = OnlineLicenseValidator("https://api/validate", SECRET, session=session)
        info = validator.validate("key", "DEVICE1")
        self.assertTrue(info.valid)
        self.assertEqual(info.source, "online")
        self.assertEqual(info.owner, "Shop A")

    def test_server_verdict_invalid_is_authoritative(self) -> None:
        session = _FakeSession(_FakeResponse(200, {"valid": False, "reason": "License is not active"}))
        validator = OnlineLicenseValidator("https://api/validate", SECRET, session=session)
        info = validator.validate("key", "DEVICE1")
        self.assertFalse(info.valid)
        self.assertEqual(info.reason, "License is not active")

    def test_network_error_falls_back_to_offline(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET, device_id="DEVICE1")

        def boom():
            raise requests.exceptions.ConnectionError("down")

        session = _FakeSession(boom)
        validator = OnlineLicenseValidator("https://api/validate", SECRET, grace_days=7, session=session)
        info = validator.validate(key, "DEVICE1")
        self.assertTrue(info.valid)
        self.assertEqual(info.source, "offline")

    def test_http_error_falls_back_to_offline(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET, device_id="DEVICE1")
        session = _FakeSession(_FakeResponse(500, {}))
        validator = OnlineLicenseValidator("https://api/validate", SECRET, session=session)
        info = validator.validate(key, "DEVICE1")
        self.assertTrue(info.valid)
        self.assertEqual(info.source, "offline")

    def test_no_fallback_returns_unreachable(self) -> None:
        session = _FakeSession(_FakeResponse(500, {}))
        validator = OnlineLicenseValidator(
            "https://api/validate", SECRET, fallback_offline=False, session=session
        )
        info = validator.validate("key", "DEVICE1")
        self.assertFalse(info.valid)
        self.assertEqual(info.reason, "License server unreachable")

    def test_empty_endpoint_uses_offline(self) -> None:
        key = generate_key("Shop A", date.today() + timedelta(days=30), SECRET, device_id="DEVICE1")
        validator = OnlineLicenseValidator("", SECRET, session=_FakeSession(_FakeResponse(200, {})))
        info = validator.validate(key, "DEVICE1")
        self.assertTrue(info.valid)
        self.assertEqual(info.source, "offline")


class BuildStoreTests(unittest.TestCase):
    def _config(self, online_enabled: bool) -> SimpleNamespace:
        return SimpleNamespace(
            license_key_file="data/license.json",
            license_secret=SECRET,
            license_grace_days=7,
            license_online_enabled=online_enabled,
            license_online_endpoint="https://api/validate",
            license_online_timeout_sec=4,
            license_online_fallback_offline=True,
        )

    def test_offline_build_uses_offline_validator(self) -> None:
        store = build_license_store(self._config(online_enabled=False))
        self.assertIsInstance(store.validator, OfflineLicenseValidator)

    def test_online_build_uses_online_validator(self) -> None:
        store = build_license_store(self._config(online_enabled=True))
        self.assertIsInstance(store.validator, OnlineLicenseValidator)

    def test_store_status_without_key(self) -> None:
        store = LicenseStore("data/nonexistent.json", OfflineLicenseValidator(SECRET))
        info = store.status()
        self.assertFalse(info.valid)
        self.assertEqual(info.reason, "No license key installed")


if __name__ == "__main__":
    unittest.main()
