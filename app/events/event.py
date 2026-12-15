import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional

INTRUSION = "INTRUSION"
WEAPON_THREAT = "WEAPON_THREAT"
FIRE = "FIRE"
SMOKE = "SMOKE"
LOITERING = "LOITERING"


def _new_event_id() -> str:
    return f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"


@dataclass
class SecurityEvent:
    event_type: str
    camera_id: str
    timestamp: float
    severity: str = "MEDIUM"
    object_id: Optional[str] = None
    confidence: Optional[float] = None
    zone: Optional[str] = None
    bbox: Optional[list] = None
    evidence_path: Optional[str] = None
    message: str = ""
    event_id: str = field(default_factory=_new_event_id)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SecurityEvent":
        return cls(**data)

    @staticmethod
    def severity_for(event_type: str) -> str:
        if event_type in (WEAPON_THREAT, FIRE, SMOKE):
            return "HIGH"
        if event_type == LOITERING:
            return "LOW"
        return "MEDIUM"
