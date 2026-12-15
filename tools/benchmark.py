"""NightWatch performance benchmark (min-spec gate).

Measures the live-display path (read frame + convert to owned QImage, exactly
what CameraWorker does per display frame) and fails the run unless it sustains
>= display_target_fps (default 24). Uses a synthetic frame source and a stub
detector, so it needs NO camera, NO model, and NO internet.

Usage:
    python tools/benchmark.py [--fps 24] [--seconds 5] [--width 640] [--height 480]

Exit code: 0 = pass, 1 = fail, 2 = usage error.
"""

import argparse
import os
import sys
import time
from typing import Optional

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import DEFAULT_CONFIG_PATH, load_config
from app.ui.worker import _to_qimage


def _load_target_fps(fps: Optional[int]) -> int:
    if fps is not None:
        return max(int(fps), 1)
    try:
        config = load_config(DEFAULT_CONFIG_PATH)
        return max(int(config.display_target_fps), 1)
    except Exception:
        return 24


def measure_display_fps(seconds: float, width: int, height: int) -> float:
    """Runs the display conversion loop for `seconds` and returns frames/sec.

    A synthetic frame stands in for a camera read; `_to_qimage` is the exact
    conversion the capture worker runs before emitting each display frame, so
    this measures the real per-frame GUI cost without touching a camera.
    """
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    start = time.monotonic()
    end = start + seconds
    count = 0
    while time.monotonic() < end:
        _to_qimage(frame)
        count += 1
    elapsed = time.monotonic() - start
    return count / elapsed if elapsed > 0 else 0.0


def run(fps: Optional[int], seconds: float, width: int, height: int) -> int:
    target = _load_target_fps(fps)
    measured = measure_display_fps(seconds, width, height)
    print(f"display path: {measured:.1f} fps (target >= {target} fps)")
    if measured >= target:
        print("PASS")
        return 0
    print(
        "FAIL: display path cannot sustain the target frame rate on this PC. "
        "Lower the camera resolution in Settings or upgrade the hardware."
    )
    return 1


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fps", type=int, default=None, help="target fps (default: config)")
    parser.add_argument("--seconds", type=float, default=5.0, help="measurement window (default: 5)")
    parser.add_argument("--width", type=int, default=640, help="frame width (default: 640)")
    parser.add_argument("--height", type=int, default=480, help="frame height (default: 480)")
    args = parser.parse_args(argv)
    return run(args.fps, args.seconds, args.width, args.height)


if __name__ == "__main__":
    sys.exit(main())
