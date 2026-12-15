import tempfile
import unittest
from pathlib import Path

from app.events.event import INTRUSION, SecurityEvent
from app.events.store import EventStore


def _event(timestamp: float, message: str = "INTRUSION detected") -> SecurityEvent:
    return SecurityEvent(
        event_type=INTRUSION,
        camera_id="camera-0",
        timestamp=timestamp,
        severity="MEDIUM",
        message=message,
        evidence_path="data/snapshots/intrusion.jpg",
    )


class EventStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = EventStore(Path(self._tmp.name) / "events.db")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_record_and_recent_roundtrip(self) -> None:
        event = _event(1000.0)
        self.store.record(event)
        stored = self.store.recent(limit=10)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].event_id, event.event_id)
        self.assertEqual(stored[0].message, event.message)
        self.assertEqual(stored[0].evidence_path, event.evidence_path)
        self.assertEqual(stored[0].event_type, INTRUSION)

    def test_recent_orders_newest_first(self) -> None:
        self.store.record(_event(1000.0, "first"))
        self.store.record(_event(2000.0, "second"))
        recent = self.store.recent(limit=10)
        self.assertEqual([event.message for event in recent], ["second", "first"])

    def test_recent_respects_limit(self) -> None:
        for index in range(5):
            self.store.record(_event(float(index), str(index)))
        recent = self.store.recent(limit=2)
        self.assertEqual(len(recent), 2)

    def test_count_since(self) -> None:
        self.store.record(_event(1000.0))
        self.store.record(_event(2000.0))
        self.store.record(_event(3000.0))
        self.assertEqual(self.store.count_since(1500.0), 2)

    def test_record_twice_replaces(self) -> None:
        event = _event(1000.0)
        self.store.record(event)
        self.store.record(event)
        self.assertEqual(self.store.count_since(0.0), 1)

    def test_store_persists_across_instances(self) -> None:
        path = Path(self._tmp.name) / "persist.db"
        first = EventStore(path)
        first.record(_event(1000.0))
        second = EventStore(path)
        self.assertEqual(len(second.recent(limit=10)), 1)


if __name__ == "__main__":
    unittest.main()
