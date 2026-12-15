import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from app.security import (
    validate_config_value,
    validate_camera_source,
    validate_territory_points,
    validate_whatsapp_number,
    get_secure_default_secret,
    sanitize_for_log,
    mask_secret,
)

logger = logging.getLogger(__name__)


def _resolve_config_path() -> Path:
    """Return a writable path for config.yaml.

    - When frozen (PyInstaller): next to the .exe.
      On first run the bundled default is copied from _MEIPASS so the
      license secret (and all tunables) survive intact.
    - When running from source: project root (two levels up from this file).
    - Fallback: %APPDATA%/NightWatch if neither location is writable.
    """
    import shutil

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidate = exe_dir / "config.yaml"

        if not candidate.exists():
            # First run: copy the bundled default from PyInstaller's temp dir
            # so the license secret and all settings are correct out-of-the-box.
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                for sub in (Path(meipass), Path(meipass) / "_internal"):
                    bundled = sub / "config.yaml"
                    if bundled.exists():
                        try:
                            shutil.copy2(bundled, candidate)
                            logger.info("Copied bundled config to %s", candidate)
                        except OSError as err:
                            logger.warning("Could not copy bundled config: %s", err)
                        break
            # If copy failed or no _MEIPASS, check _internal next to exe
            if not candidate.exists():
                internal = exe_dir / "_internal" / "config.yaml"
                if internal.exists():
                    try:
                        shutil.copy2(internal, candidate)
                    except OSError:
                        pass

        # If still missing (totally fresh install with no bundled config), try to
        # create a placeholder — load_config will error with a clear message.
        if not candidate.exists():
            try:
                candidate.touch()
            except OSError:
                pass

        return candidate

    # Source / dev mode — config lives at the project root
    base = Path(__file__).resolve().parents[1]
    candidate = base / "config.yaml"
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        if not candidate.exists():
            candidate.touch()
        return candidate
    except OSError:
        pass

    # Fallback to per-user AppData
    appdata = Path(os.environ.get("APPDATA", Path.home())) / "NightWatch"
    try:
        appdata.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    logger.warning(
        "Cannot write config.yaml in %s — using fallback location %s",
        base,
        appdata,
    )
    return appdata / "config.yaml"


DEFAULT_CONFIG_PATH = _resolve_config_path()

# No hardcoded defaults - must be configured via config.yaml or env vars
LICENSE_SECRET_ENV = "NIGHTWATCH_LICENSE_SECRET"
WHATSAPP_TOKEN_ENV = "NIGHTWATCH_WHATSAPP_TOKEN"

CONFIG_HEADER = (
    "# NightWatch configuration - written by the app settings UI.\n"
    "# All tunables live here. Never hardcode values in code.\n"
)


@dataclass
class CameraSpec:
    """One camera feed in the monitoring grid.

    `enabled` controls whether the feed is shown/read at all; `ai_enabled`
    controls whether NightWatch runs person detection + territory checks on
    it. Each camera carries its own territory marker (area polygon or crossing
    line) drawn by the shopkeeper in the UI.
    """

    name: str
    source: str
    enabled: bool = True
    ai_enabled: bool = True
    territory_mode: str = "none"
    territory_points: List[Tuple[float, float]] = field(default_factory=list)
    territory_line: List[Tuple[float, float]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "source": self.source,
            "enabled": self.enabled,
            "ai_enabled": self.ai_enabled,
            "territory": {
                "mode": self.territory_mode,
                "points": [list(point) for point in self.territory_points],
                "line": [list(point) for point in self.territory_line],
            },
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], index: int = 0) -> "CameraSpec":
        source = data.get("source")
        if not source:
            raise ValueError("Camera source is required")
        territory = data.get("territory", {}) or {}
        return cls(
            name=str(data.get("name") or f"Camera {index + 1}"),
            source=str(source),
            enabled=bool(data.get("enabled", True)),
            ai_enabled=bool(data.get("ai_enabled", True)),
            territory_mode=str(territory.get("mode", "none")),
            territory_points=_parse_points(territory.get("points", [])),
            territory_line=_parse_points(territory.get("line", [])),
        )


@dataclass
class AppConfig:
    source: str
    width: Optional[int]
    height: Optional[int]
    read_timeout_sec: float
    reconnect_attempts: int
    reconnect_delay_sec: float
    analyze_fps: float
    detector_name: str
    detect_classes: List[str]
    confidence_threshold: float
    rfdetr_model_size: str
    rfdetr_checkpoint: Optional[str]
    geofence_points: List[Tuple[float, float]]
    geofence_mode: str
    geofence_line: List[Tuple[float, float]]
    night_window_enabled: bool
    night_start: str
    night_end: str
    debounce_required_seconds: float
    debounce_cooldown_seconds: float
    alert_channel: str
    whatsapp_number: str
    whatsapp_wait_time: int
    whatsapp_close_time: int
    whatsapp_cloud_phone_id: str
    whatsapp_cloud_token: str
    whatsapp_cloud_template: str
    whatsapp_cloud_language: str
    license_grace_days: int
    license_secret: str
    license_key_file: Path
    license_online_enabled: bool
    license_online_endpoint: str
    license_online_timeout_sec: int
    license_online_fallback_offline: bool
    cloud_enabled: bool
    cloud_endpoint: str
    cloud_heartbeat_interval_sec: int
    store_database: Path
    snapshots_directory: Path
    log_level: str
    display_target_fps: int = 24
    ai_inference_timeout_sec: float = 5.0
    ai_slow_passes_before_degrade: int = 3
    fire_smoke_enabled: bool = True
    fire_smoke_interval_sec: float = 3.0
    fire_smoke_degraded_interval_sec: float = 15.0
    fire_smoke_model_size: str = "nano"
    fire_smoke_checkpoint: Optional[str] = None
    weapon_refine_enabled: bool = True
    refine_margin_scale: float = 0.3
    refine_confidence_threshold: float = 0.6
    max_refine_boxes: int = 8
    fire_smoke_required_seconds: float = 2.0
    fire_smoke_cooldown_seconds: float = 60.0
    loiter_seconds: float = 30.0
    loiter_cooldown_seconds: float = 120.0
    class_confidences: Dict[str, float] = field(default_factory=dict)
    verification_dir: Path = Path("data/verification")
    sources: List[CameraSpec] = field(default_factory=list)
    yolo_weights: str = "yolov8n.pt"  # person + vehicles (COCO weights, no training needed)


def _parse_points(raw: List[List[float]]) -> List[Tuple[float, float]]:
    points: List[Tuple[float, float]] = []
    for entry in raw:
        if len(entry) != 2:
            raise ValueError(f"Geofence point must have exactly 2 values, got {entry}")
        points.append((float(entry[0]), float(entry[1])))
    return points


def _parse_class_confidences(
    raw: Dict[str, Any],
) -> Dict[str, float]:
    """Per-class confidence overrides, e.g. {person: 0.5, weapon: 0.6, fire: 0.5}."""
    parsed: Dict[str, float] = {}
    for object_type, value in raw.items():
        try:
            parsed[str(object_type)] = float(value)
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid confidence for class %r", object_type)
    return parsed


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw: Dict[str, Any] = yaml.safe_load(handle) or {}

    camera = raw.get("camera", {})
    pipeline = raw.get("pipeline", {})
    model = raw.get("model", {})
    rfdetr_cfg = model.get("rfdetr", {})
    yolo_cfg = model.get("yolo", {})
    geofence = raw.get("geofence", {})
    night = raw.get("night_window", {})
    debounce = raw.get("debounce", {})
    alert = raw.get("alert", {})
    snapshots = raw.get("snapshots", {})
    license_cfg = raw.get("license", {})
    license_online_cfg = license_cfg.get("online", {})
    logging_cfg = raw.get("logging", {})
    performance = raw.get("performance", {})
    threat = raw.get("threat", {})

    sources = _parse_sources(camera, geofence)

    # Validate and sanitize inputs
    source = validate_camera_source(str(camera.get("source", "0")))
    
    license_secret = get_secure_default_secret(
        str(license_cfg.get("secret", "")),
        LICENSE_SECRET_ENV,
        default=None  # Will warn and generate ephemeral if not set
    )

    whatsapp_token = get_secure_default_secret(
        str(alert.get("whatsapp_cloud_token", "")),
        WHATSAPP_TOKEN_ENV,
        default=None
    )

    config = AppConfig(
        source=source,
        width=validate_config_value("camera.width", camera.get("width"), (int, type(None)), min_val=1, max_val=7680),
        height=validate_config_value("camera.height", camera.get("height"), (int, type(None)), min_val=1, max_val=4320),
        read_timeout_sec=validate_config_value("camera.read_timeout_sec", float(camera.get("read_timeout_sec", 3.0)), float, min_val=0.1, max_val=60.0),
        reconnect_attempts=validate_config_value("camera.reconnect_attempts", int(camera.get("reconnect_attempts", 5)), int, min_val=0, max_val=100),
        reconnect_delay_sec=validate_config_value("camera.reconnect_delay_sec", float(camera.get("reconnect_delay_sec", 5.0)), float, min_val=0.1, max_val=300.0),
        analyze_fps=validate_config_value("pipeline.analyze_fps", float(pipeline.get("analyze_fps", 1.0)), float, min_val=0.1, max_val=30.0),
        detector_name=validate_config_value("model.detector", str(model.get("detector", "yolo")), str, choices=["yolo", "rfdetr"]),
        detect_classes=[str(c) for c in model.get("classes", ["person"])],
        confidence_threshold=validate_config_value("model.confidence_threshold", float(model.get("confidence_threshold", 0.5)), float, min_val=0.01, max_val=1.0),
        rfdetr_model_size=validate_config_value("model.rfdetr.model_size", str(rfdetr_cfg.get("model_size", "base")), str, choices=["nano", "small", "base", "large"]),
        rfdetr_checkpoint=rfdetr_cfg.get("checkpoint"),
        yolo_weights=str(yolo_cfg.get("weights", "yolov8n.pt")),
        geofence_points=validate_territory_points(geofence.get("points", [])),
        geofence_mode=validate_config_value("geofence.mode", str(geofence.get("mode", "none")), str, choices=["none", "area", "line"]),
        geofence_line=validate_territory_points(geofence.get("line", []), max_points=2),
        night_window_enabled=bool(night.get("enabled", True)),
        night_start=validate_config_value("night_window.start", str(night.get("start", "21:00")), str),
        night_end=validate_config_value("night_window.end", str(night.get("end", "06:00")), str),
        debounce_required_seconds=validate_config_value("debounce.required_seconds", float(debounce.get("required_seconds", 3.0)), float, min_val=0.0, max_val=3600.0),
        debounce_cooldown_seconds=validate_config_value("debounce.cooldown_seconds", float(debounce.get("cooldown_seconds", 60.0)), float, min_val=0.0, max_val=86400.0),
        alert_channel=validate_config_value("alert.channel", str(alert.get("channel", "log")), str, choices=["log", "whatsapp", "whatsapp_cloud"]),
        whatsapp_number=validate_whatsapp_number(str(alert.get("whatsapp_number", ""))) if alert.get("whatsapp_number") else "",
        whatsapp_wait_time=validate_config_value("alert.whatsapp_wait_time", int(alert.get("whatsapp_wait_time", 20)), int, min_val=5, max_val=300),
        whatsapp_close_time=validate_config_value("alert.whatsapp_close_time", int(alert.get("whatsapp_close_time", 10)), int, min_val=1, max_val=60),
        whatsapp_cloud_phone_id=str(alert.get("whatsapp_cloud_phone_id", "")),
        whatsapp_cloud_token=whatsapp_token,
        whatsapp_cloud_template=validate_config_value("alert.whatsapp_cloud_template", str(alert.get("whatsapp_cloud_template", "nightwatch_alert")), str),
        whatsapp_cloud_language=validate_config_value("alert.whatsapp_cloud_language", str(alert.get("whatsapp_cloud_language", "en")), str),
        license_grace_days=validate_config_value("license.grace_days", int(license_cfg.get("grace_days", 7)), int, min_val=0, max_val=365),
        license_secret=license_secret,
        license_key_file=Path(license_cfg.get("key_file", "data/license.json")),
        license_online_enabled=bool(license_online_cfg.get("enabled", False)),
        license_online_endpoint=validate_config_value("license.online.endpoint", str(
            license_online_cfg.get(
                "endpoint", "https://nightwatch-api.example.com/api/v1/license/validate"
            )
        ), str),
        license_online_timeout_sec=validate_config_value("license.online.timeout_sec", int(license_online_cfg.get("timeout_sec", 4)), int, min_val=1, max_val=30),
        license_online_fallback_offline=bool(license_online_cfg.get("fallback_offline", True)),
        cloud_enabled=bool(raw.get("cloud", {}).get("enabled", False)),
        cloud_endpoint=str(raw.get("cloud", {}).get("endpoint", "")),
        cloud_heartbeat_interval_sec=validate_config_value("cloud.heartbeat_interval_sec", int(raw.get("cloud", {}).get("heartbeat_interval_sec", 300)), int, min_val=60, max_val=86400),
        store_database=Path(raw.get("store", {}).get("database", "data/events.db")),
        snapshots_directory=Path(snapshots.get("directory", "data/snapshots")),
        log_level=validate_config_value("logging.level", str(logging_cfg.get("level", "INFO")), str, choices=["DEBUG", "INFO", "WARNING", "ERROR"]),
        display_target_fps=validate_config_value("performance.display_target_fps", int(performance.get("display_target_fps", 24)), int, min_val=1, max_val=60),
        ai_inference_timeout_sec=validate_config_value("performance.ai_inference_timeout_sec", float(performance.get("ai_inference_timeout_sec", 5.0)), float, min_val=0.1, max_val=60.0),
        ai_slow_passes_before_degrade=validate_config_value("performance.ai_slow_passes_before_degrade", int(performance.get("ai_slow_passes_before_degrade", 3)), int, min_val=1, max_val=20),
        fire_smoke_enabled=bool(threat.get("fire_smoke_enabled", True)),
        fire_smoke_interval_sec=validate_config_value("threat.fire_smoke_interval_sec", float(threat.get("fire_smoke_interval_sec", 3.0)), float, min_val=0.5, max_val=300.0),
        fire_smoke_degraded_interval_sec=validate_config_value("threat.fire_smoke_degraded_interval_sec", float(threat.get("fire_smoke_degraded_interval_sec", 15.0)), float, min_val=1.0, max_val=3600.0),
        fire_smoke_model_size=validate_config_value("threat.fire_smoke_model_size", str(threat.get("fire_smoke_model_size", "nano")), str, choices=["nano", "small", "base", "large"]),
        fire_smoke_checkpoint=threat.get("fire_smoke_checkpoint"),
        weapon_refine_enabled=bool(threat.get("weapon_refine_enabled", True)),
        refine_margin_scale=validate_config_value("threat.refine_margin_scale", float(threat.get("refine_margin_scale", 0.3)), float, min_val=0.0, max_val=1.0),
        refine_confidence_threshold=validate_config_value("threat.refine_confidence_threshold", float(threat.get("refine_confidence_threshold", 0.6)), float, min_val=0.01, max_val=1.0),
        max_refine_boxes=validate_config_value("threat.max_refine_boxes", int(threat.get("max_refine_boxes", 8)), int, min_val=1, max_val=50),
        fire_smoke_required_seconds=validate_config_value("threat.fire_smoke_required_seconds", float(threat.get("fire_smoke_required_seconds", 2.0)), float, min_val=0.0, max_val=3600.0),
        fire_smoke_cooldown_seconds=validate_config_value("threat.fire_smoke_cooldown_seconds", float(threat.get("fire_smoke_cooldown_seconds", 60.0)), float, min_val=0.0, max_val=86400.0),
        loiter_seconds=validate_config_value("threat.loiter_seconds", float(threat.get("loiter_seconds", 30.0)), float, min_val=1.0, max_val=3600.0),
        loiter_cooldown_seconds=validate_config_value("threat.loiter_cooldown_seconds", float(threat.get("loiter_cooldown_seconds", 120.0)), float, min_val=0.0, max_val=86400.0),
        class_confidences=_parse_class_confidences(threat.get("class_confidences", {})),
        verification_dir=Path(threat.get("verification_dir", "data/verification")),
        sources=sources,
    )

    # The primary camera's territory lives in config.sources[0].territory_*
    # (per-camera geofence). No longer mirrored to legacy geofence block;
    # derive geofence from sources if present, otherwise leave as defaults.
    if sources:
        primary = sources[0]
        geofence_mode = primary.territory_mode
        geofence_points = list(primary.territory_points)
        geofence_line = list(primary.territory_line)
    else:
        geofence_mode = "none"
        geofence_points = []
        geofence_line = []

    config.geofence_mode = geofence_mode
    config.geofence_points = geofence_points
    config.geofence_line = geofence_line

    logger.info("Config loaded from %s", path)
    return config


def _parse_sources(camera: Dict[str, Any], geofence: Dict[str, Any]) -> List[CameraSpec]:
    """Builds the camera list, falling back to the legacy single source."""
    sources: List[CameraSpec] = []
    for index, entry in enumerate(camera.get("sources", []) or []):
        if not isinstance(entry, dict):
            continue
        try:
            # Validate source URL before creating CameraSpec
            source_val = entry.get("source")
            if source_val:
                validate_camera_source(str(source_val))
            sources.append(CameraSpec.from_dict(entry, index))
        except ValueError as e:
            logger.warning("Skipping invalid camera source entry %d: %s", index, e)

    if not sources:
        source = validate_camera_source(str(camera.get("source", "0")))
        sources.append(
            CameraSpec(
                name="Main Camera",
                source=source,
                enabled=True,
                ai_enabled=True,
                territory_mode=str(geofence.get("mode", "none")),
                territory_points=_parse_points(geofence.get("points", [])),
                territory_line=_parse_points(geofence.get("line", [])),
            )
        )
    return sources


def save_config(config: AppConfig, path: Path = None) -> None:
    """Writes the full config back to disk (used by the UI settings)."""
    if path is None:
        path = DEFAULT_CONFIG_PATH
    if config.sources:
        source = config.sources[0].source
        sources_data = [camera.to_dict() for camera in config.sources]
        geofence_mode = config.sources[0].territory_mode
        geofence_points = [list(p) for p in config.sources[0].territory_points]
        geofence_line = [list(p) for p in config.sources[0].territory_line]
    else:
        source = config.source
        sources_data = []
        geofence_mode = config.geofence_mode
        geofence_points = [list(point) for point in config.geofence_points]
        geofence_line = [list(point) for point in config.geofence_line]

    data = {
        "camera": {
            "source": source,
            "sources": sources_data,
            "width": config.width,
            "height": config.height,
            "read_timeout_sec": config.read_timeout_sec,
            "reconnect_attempts": config.reconnect_attempts,
            "reconnect_delay_sec": config.reconnect_delay_sec,
        },
        "pipeline": {"analyze_fps": config.analyze_fps},
        "model": {
            "detector": config.detector_name,
            "classes": config.detect_classes,
            "confidence_threshold": config.confidence_threshold,
            "rfdetr": {
                "model_size": config.rfdetr_model_size,
                "checkpoint": config.rfdetr_checkpoint,
            },
        },
        "geofence": {
            "mode": geofence_mode,
            "points": geofence_points,
            "line": geofence_line,
        },
        "night_window": {
            "enabled": config.night_window_enabled,
            "start": config.night_start,
            "end": config.night_end,
        },
        "debounce": {
            "required_seconds": config.debounce_required_seconds,
            "cooldown_seconds": config.debounce_cooldown_seconds,
        },
        "alert": {
            "channel": config.alert_channel,
            "whatsapp_number": config.whatsapp_number,
            "whatsapp_wait_time": config.whatsapp_wait_time,
            "whatsapp_close_time": config.whatsapp_close_time,
            "whatsapp_cloud_phone_id": config.whatsapp_cloud_phone_id,
            "whatsapp_cloud_token": config.whatsapp_cloud_token,
            "whatsapp_cloud_template": config.whatsapp_cloud_template,
            "whatsapp_cloud_language": config.whatsapp_cloud_language,
        },
        "license": {
            "grace_days": config.license_grace_days,
            "secret": config.license_secret,
            "key_file": str(config.license_key_file),
            "online": {
                "enabled": config.license_online_enabled,
                "endpoint": config.license_online_endpoint,
                "timeout_sec": config.license_online_timeout_sec,
                "fallback_offline": config.license_online_fallback_offline,
            },
        },
        "store": {"database": str(config.store_database)},
        "cloud": {
            "enabled": config.cloud_enabled,
            "endpoint": config.cloud_endpoint,
            "heartbeat_interval_sec": config.cloud_heartbeat_interval_sec,
        },
        "snapshots": {"directory": str(config.snapshots_directory)},
        "logging": {"level": config.log_level},
        "performance": {
            "display_target_fps": config.display_target_fps,
            "ai_inference_timeout_sec": config.ai_inference_timeout_sec,
            "ai_slow_passes_before_degrade": config.ai_slow_passes_before_degrade,
        },
        "threat": {
            "fire_smoke_enabled": config.fire_smoke_enabled,
            "fire_smoke_interval_sec": config.fire_smoke_interval_sec,
            "fire_smoke_degraded_interval_sec": config.fire_smoke_degraded_interval_sec,
            "fire_smoke_model_size": config.fire_smoke_model_size,
            "fire_smoke_checkpoint": config.fire_smoke_checkpoint,
            "weapon_refine_enabled": config.weapon_refine_enabled,
            "refine_margin_scale": config.refine_margin_scale,
            "refine_confidence_threshold": config.refine_confidence_threshold,
            "max_refine_boxes": config.max_refine_boxes,
            "fire_smoke_required_seconds": config.fire_smoke_required_seconds,
            "fire_smoke_cooldown_seconds": config.fire_smoke_cooldown_seconds,
            "loiter_seconds": config.loiter_seconds,
            "loiter_cooldown_seconds": config.loiter_cooldown_seconds,
            "class_confidences": config.class_confidences,
            "verification_dir": str(config.verification_dir),
        },
    }
    path.write_text(CONFIG_HEADER + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    logger.info("Config saved to %s (secrets stored in env vars, not in file)", path)
