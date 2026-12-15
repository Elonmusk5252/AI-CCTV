# CODING_STANDARDS.md — "No bugs" coding rules

These rules exist so code is predictable, testable, and never silently broken.
Every module in this project follows them.

---

## 1. Python version & style

- Python 3.11+ (current venv is 3.12).
- Use **type hints on every function signature** and public attribute.
- Use **dataclasses** for data models (`Detection`, `SecurityEvent`, `Zone`).
- Use **classes** for engines/objects that hold state or dependencies.
- Prefer small, pure functions for logic (geometry, debounce math) — easy to test.

## 2. Configuration over hardcoding

- **No magic numbers or hardcoded strings in code.**
- All tunables live in `config.yaml` and are loaded through `app/config.py`.
- Module constants are ONLY for fixed, non-behavioural values (e.g. class names).

## 3. Logging

- Each module creates its own logger: `logger = logging.getLogger(__name__)`.
- Log every important action: connected, detection, rule fired, event created, alert sent.
- Use `logger.exception(...)` inside `except` blocks (captures traceback).
- Never `print()` for diagnostics.

## 4. Error handling

- Raise `RuntimeError("clear message")` (or specific exceptions) with context —
  never bare `raise`, never silently swallow errors.
- Every `except` must either log, re-raise, or return a defined fallback. Never pass.
- Guard empty/None inputs at the top of functions (`frame is None` / `frame.size == 0`).

## 5. One file = one responsibility

- Files stay small (< ~200 lines). If a file grows, split it.
- No "utils.py" dumping ground. Put helpers where they belong
  (e.g. polygon math lives in `vision/geometry.py`).

## 6. Interfaces over implementations

- Depend on the interface, not the concrete model:
  `detector: Detector`, `sender: AlertSender`.
- New AI models and new alert channels plug in behind these interfaces
  WITHOUT touching callers.

## 7. Testing (mandatory)

- Every pure-logic module has a test in `tests/` named `test_<module>.py`.
- Tests must NOT require a real YOLO model, a camera, or the internet.
  Use stub/fake implementations behind interfaces.
- Run before finishing any task:
  `python -m unittest discover -s tests -v`

## 8. Dependencies

- Before adding a library, justify it: why needed, the alternative, the risk.
- Only add to `requirements.txt` when truly needed.
- No `pip install` during a coding session unless the user approves.

## 9. Git / files

- No generated junk in the repo (`__pycache__`, `.pyc`, `*.onnx`, `*.pt`,
  `data/snapshots/*`, RTSP URLs with credentials, license keys).
- Keep `.gitignore` updated.
- Only commit when the user explicitly asks.

## 10. Definition of "done"

Code exists → runs → errors handled → tested → documented in `PROGRESS.md`.
If any of these is missing, the task is NOT done — say so clearly.
