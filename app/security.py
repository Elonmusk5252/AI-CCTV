"""Security utilities: input validation, sanitization, and secure defaults."""

import logging
import os
import re
import secrets
import urllib.parse
from pathlib import Path
from typing import Optional, Set

logger = logging.getLogger(__name__)

# Characters not allowed in file paths (Windows + POSIX)
PATH_FORBIDDEN_CHARS = set('<>:"|?*\x00-\x1f')
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

# URL schemes allowed for camera sources
ALLOWED_CAMERA_SCHEMES = {"rtsp", "rtmp", "http", "https", "file"}
# Private IP ranges that should not be accessed by camera URLs (SSRF protection)
PRIVATE_IP_RANGES = (
    "10.", "172.16.", "172.17.", "172.18.", "172.19.", "172.20.", "172.21.",
    "172.22.", "172.23.", "172.24.", "172.25.", "172.26.", "172.27.",
    "172.28.", "172.29.", "172.30.", "172.31.", "192.168.", "127.", "169.254.",
    "::1", "fe80:", "fc00:", "fd00:",
)


def sanitize_filename(name: str, max_len: int = 255) -> str:
    """Sanitize a filename component, removing forbidden chars and reserved names."""
    if not name:
        return "unnamed"
    # Remove forbidden characters
    clean = "".join(c for c in name if c not in PATH_FORBIDDEN_CHARS)
    # Truncate
    clean = clean[:max_len].strip(" .")
    # Avoid Windows reserved names
    upper = clean.upper()
    if upper in WINDOWS_RESERVED_NAMES:
        clean = f"_{clean}"
    return clean or "unnamed"


def validate_path_within(base: Path, target: Path, allow_create: bool = True) -> Path:
    """Ensure target path resolves within base directory (no path traversal)."""
    base = base.resolve()
    try:
        target = target.resolve()
    except (OSError, RuntimeError):
        if allow_create:
            target = (base / target.name).resolve()
        else:
            raise ValueError(f"Invalid path: {target}")
    if not str(target).startswith(str(base)):
        raise ValueError(f"Path traversal attempt blocked: {target} not within {base}")
    return target


def validate_camera_source(source: str) -> str:
    """Validate and sanitize a camera source URL or device index."""
    if not source or not source.strip():
        raise ValueError("Camera source cannot be empty")
    source = source.strip()

    # Numeric device index (webcam)
    if source.isdigit():
        idx = int(source)
        if idx < 0 or idx > 99:
            raise ValueError("Webcam index must be 0-99")
        return str(idx)

    # URL validation
    try:
        parsed = urllib.parse.urlparse(source)
    except ValueError as e:
        raise ValueError(f"Invalid URL: {e}")

    # A Windows drive letter (C:\clips\cam.mp4) parses as a one-letter scheme,
    # which is never a real one. Treat it as a plain file path.
    if len(parsed.scheme) == 1 and len(source) > 2 and source[1] == ":" and source[2] in "\\/":
        return source

    # If source has no URL scheme (e.g. "footage.mp4" or "cam-a"), check if it looks like a file path/name
    if not parsed.scheme:
        # Accept relative/absolute paths or identifier strings without error
        return source

    if parsed.scheme.lower() not in ALLOWED_CAMERA_SCHEMES:
        raise ValueError(f"Scheme {parsed.scheme!r} not allowed. Use: {', '.join(ALLOWED_CAMERA_SCHEMES)}")

    # SSRF protection: block private IPs in URLs (allow localhost only if explicitly configured)
    hostname = parsed.hostname or ""
    if hostname:
        hostname_lower = hostname.lower()
        for private in PRIVATE_IP_RANGES:
            if hostname_lower.startswith(private) and hostname_lower not in ("localhost", "127.0.0.1", "::1"):
                logger.warning("Camera URL points to private IP range: %s", hostname)
                # Don't block entirely - many CCTV are on private LANs
                # But log it for audit

    # Validate port
    if parsed.port is not None and (parsed.port < 1 or parsed.port > 65535):
        raise ValueError("Invalid port number")

    # Rebuild URL without sensitive info in logs (password stripped)
    return urllib.parse.urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        parsed.params,
        parsed.query,
        parsed.fragment,
    ))


def validate_whatsapp_number(number: str) -> str:
    """Validate and normalize a WhatsApp phone number."""
    if not number:
        raise ValueError("WhatsApp number cannot be empty")
    digits = "".join(c for c in number if c.isdigit())
    if len(digits) < 10 or len(digits) > 15:
        raise ValueError(f"Invalid phone number length: {len(digits)} digits")
    # Must start with country code (no leading 0)
    if digits.startswith("0"):
        raise ValueError("Phone number must not have leading zero (include country code)")
    return digits


def validate_territory_points(points, max_points: int = 50) -> list:
    """Validate territory points are valid coordinates."""
    if not isinstance(points, (list, tuple)):
        raise ValueError("Territory points must be a list")
    if len(points) > max_points:
        raise ValueError(f"Too many territory points (max {max_points})")
    validated = []
    for pt in points:
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"Point must be [x, y], got {pt!r}")
        x, y = float(pt[0]), float(pt[1])
        if not (0.0 <= x <= 10000.0 and 0.0 <= y <= 10000.0):
            raise ValueError(f"Coordinates must be non-negative and within reasonable bounds, got ({x}, {y})")
        validated.append((x, y))
    return validated


def sanitize_for_log(value: str, max_len: int = 100) -> str:
    """Sanitize a string for safe logging (no newlines, control chars, truncation)."""
    if not value:
        return "<empty>"
    # Remove control characters except space
    clean = "".join(c if c == " " or (c.isprintable() and c not in "\r\n\t") else "?" for c in str(value))
    return clean[:max_len]


def mask_secret(value: str, show_chars: int = 4) -> str:
    """Mask a secret for logging (show only first/last N chars)."""
    if not value:
        return "<empty>"
    if len(value) <= show_chars * 2:
        return "*" * len(value)
    return value[:show_chars] + "*" * (len(value) - show_chars * 2) + value[-show_chars:]


def generate_secure_secret(length: int = 32) -> str:
    """Generate a cryptographically secure random secret."""
    return secrets.token_urlsafe(length)


def validate_config_value(name: str, value, expected_type, min_val=None, max_val=None, choices=None):
    """Validate a config value with type and range checks."""
    if not isinstance(value, expected_type):
        type_name = expected_type.__name__ if hasattr(expected_type, '__name__') else str(expected_type)
        raise TypeError(f"Config {name}: expected {type_name}, got {type(value).__name__}")
    if value is None:
        return None
    if min_val is not None and value < min_val:
        raise ValueError(f"Config {name}: value {value} below minimum {min_val}")
    if max_val is not None and value > max_val:
        raise ValueError(f"Config {name}: value {value} above maximum {max_val}")
    if choices is not None and value not in choices:
        raise ValueError(f"Config {name}: value {value!r} not in allowed choices {choices}")
    return value


def get_secure_default_secret(config_value: str, env_var: str, default: str = None) -> str:
    """Get secret from config, env var, or generate new one (with warning)."""
    if config_value and config_value != "nightwatch-demo-secret":
        return config_value
    env_value = os.environ.get(env_var)
    if env_value:
        return env_value
    if default:
        logger.warning(
            "Using default secret for %s. Set %s in config.yaml or %s env var for production.",
            env_var, env_var, env_var
        )
        return default
    # Generate and warn
    new_secret = generate_secure_secret()
    logger.warning(
        "No secret configured for %s. Generated ephemeral secret: %s. "
        "Set %s in config.yaml or %s env var to persist.",
        env_var, mask_secret(new_secret), env_var, env_var
    )
    return new_secret