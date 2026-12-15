import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import List

from app.events.event import SecurityEvent

logger = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS security_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    timestamp REAL NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    evidence_path TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}'
)
"""


class EventStore:
    """Local SQLite store for security events (works fully offline).

    Every SecurityEvent is persisted so shops keep a searchable history even
    when alerts go nowhere else. The payload column keeps the full event for
    future analytics / cloud upload without schema changes.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        # A generous busy timeout keeps the multi-camera UI from hitting
        # "database is locked" when several pipelines record events at once.
        connection = sqlite3.connect(str(self.path), timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute(_CREATE_TABLE)

    def record(self, event: SecurityEvent) -> None:
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    "INSERT OR REPLACE INTO security_events "
                    "(event_id, event_type, camera_id, timestamp, severity, message, evidence_path, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        event.event_id,
                        event.event_type,
                        event.camera_id,
                        event.timestamp,
                        event.severity,
                        event.message,
                        event.evidence_path or "",
                        json.dumps(event.to_dict()),
                    ),
                )
        logger.info("Event stored: %s", event.event_id)

    def recent(self, limit: int = 50) -> List[SecurityEvent]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT payload FROM security_events ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [SecurityEvent.from_dict(json.loads(row["payload"])) for row in rows]

    def count_since(self, timestamp: float) -> int:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS n FROM security_events WHERE timestamp >= ?",
                (timestamp,),
            ).fetchone()
        return int(row["n"])
