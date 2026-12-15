# ARCHITECTURE.md — NightWatch Design

## Product (one line)

Windows desktop app that watches a shop's CCTV feed and alerts the shopkeeper
on WhatsApp when a thief enters the marked zone (geofence) at night.

## Data flow

```
CCTV camera (RTSP)
    ↓
camera/video_reader.py   → reads frames, auto-reconnects (RTSP), skips to ~1 FPS
    ↓
vision/detector.py       → Detector interface (AI models are replaceable)
    ↓
vision/factory.py        → builds the detector from config
vision/yolo_detector.py  → YOLO person detection (DEFAULT, bundled in the exe)
vision/rfdetr_detector.py→ RF-DETR person + weapon (source runs only; needs a
                           fine-tuned checkpoint for weapons; NOT bundled)
    ↓
rules/intrusion_rule.py  → territory + night window + debounce state machine.
                           Territory is drawn per shop in the app (never
                           hard-coded): mode "area" = person center inside the
                           polygon; mode "line" = person center crosses the
                           2-point line; mode "none" = alert anywhere
    ↓
events/event.py          → SecurityEvent (the product's core output)
    ↓
events/store.py          → local SQLite event history (record/recent/count_since)
    ↓
alerts/sender.py         → AlertSender: log | WhatsApp Web (beta) | Meta Cloud API

cloud/__init__.py        → CloudReporter seam (NullCloudReporter no-op today);
                           reserved so a future online service can receive
                           events + heartbeats without touching callers.

pipeline.py              → the engine that ties the above together, one frame
                           at a time: read → detect → rule → event → alert,
                           plus event-store writes and cloud heartbeat/report.
                           Used by the PyQt6 UI worker AND the CLI (app/main.py).

UI layer (Phase 3, DONE):
  ui/app.py              → entry point (`python -m app.ui.app`); frozen-exe
                           resolution of config.yaml/data; --autostart /
                           --install-autostart / --uninstall-autostart flags
  ui/main_window.py      → live feed, Territory mode selector (None/Area/Line)
                           with click-to-draw overlays, Start/Stop license gate,
                           settings, Copy Device Code, days-left warning,
                           autostart, quit_app()
  ui/worker.py           → QThread running the Pipeline off the GUI thread
  ui/tray.py             → QSystemTrayIcon (Show/Quit) for autostart mode;
                           closing the window hides to tray while monitoring

license.py               → device id + online/offline validators + LicenseStore
                           factory (build_license_store(config)). Online mode
                           is authoritative, offline HMAC + grace as fallback.
server/                  → FastAPI + MongoDB account backend: license
                           issue/validate/admin endpoints (deployed separately).
```

Detection: `model.detector` defaults to `yolo` (bundled). `model.classes`
(default `["person"]`) decides what counts as a threat; add `"weapon"`/`"fire"`
later. RF-DETR's fine-tuned checkpoint (from
`training/cctv_weapon_rfdetr_colab.ipynb`) plugs in via the same `Detector`
interface when Colab training is done.

## Module responsibilities

| Module | Owns | Never |
|---|---|---|
| `camera/video_reader.py` | Opening source, reading frames, reconnection | AI logic |
| `vision/detector.py` | `Detection` data model + `Detector` interface | Business logic |
| `vision/factory.py` | Building the right detector from config | Business logic |
| `vision/yolo_detector.py` | YOLO person inference (default, bundled in exe) | Zones, rules, alerts |
| `vision/rfdetr_detector.py` | RF-DETR person+weapon inference (source only; not bundled) | Zones, rules, alerts |
| `vision/geometry.py` | Point-in-polygon + line-crossing math (territory) | Everything else |
| `rules/intrusion_rule.py` | Intrusion decision: territory (area/line) + hours + debounce | Frame access |
| `events/event.py` | `SecurityEvent` creation & serialization | Alert delivery |
| `events/store.py` | SQLite event history (record/recent/count_since) | Detection |
| `alerts/sender.py` | Sending alerts (interface + log + WhatsApp impls) | Detection |
| `alerts/whatsapp_cloud.py` | Meta WhatsApp Cloud API sender (template, retries) | Detection |
| `cloud/__init__.py` | `CloudReporter` seam (null impl today) for a future online service | Detection |
| `app/pipeline.py` | Orchestrating one frame: read → detect → rule → event → alert + store | Business rules |
| `app/license.py` | Device id, online/offline validators, `LicenseStore` in `data/license.json` | Everything else |
| `app/ui/worker.py` | Running the `Pipeline` on a QThread, emitting frames/events | Qt widget code |
| `app/ui/main_window.py` | Feed display, Territory drawing (area/line), settings, Start/Stop license gate, tray hooks | AI inference |
| `app/ui/tray.py` | System tray icon + menu for autostart mode | Business logic |
| `app/ui/app.py` | Qt application entry point + autostart scripts | Business logic |
| `app/config.py` | Loading/saving `config.yaml` | Everything else |
| `app/main.py` | Wiring the pipeline together (CLI) | Business logic |
| `server/app.py` | FastAPI license backend (issue/validate/admin) | Detection |
| `installer/nightwatch_installer.py` | PyQt6 setup wizard: EULA/Privacy/Bond acceptance gate → copy app tree → acceptance record, shortcuts, uninstaller | Detection |
| `packaging/legal/*.txt` | EULA / Privacy Policy / Bond drafts (no-detection disclaimer + testing-data consent) | Anything else |

## Key principles

1. **AI models are replaceable.** Business code never checks "did YOLO detect
   class 0". It checks `detection.type == PERSON`. Swapping person-YOLO for a
   weapon-ONNX must not touch anything outside `vision/`.
2. **Events are the product.** Everything eventually becomes a `SecurityEvent`,
   which is stored locally (SQLite) and may be reported to a future cloud.
3. **Rules cannot touch video frames directly.** They receive detections only.
4. **Config over hardcoding.** No magic numbers — everything lives in `config.yaml`.
5. **Detection is not the product.** Detection → Rule → Event → Alert.
6. **Local-first, cloud-ready.** Everything runs offline; a `CloudReporter` seam
   exists so a future online service slots in without refactoring.
7. **Auth online, data local.** MongoDB is used ONLY for account management /
   license validation (with offline fallback). No customer video/data leaves the PC.

## Detection strategy (the "resilient" design)

Directly detecting "breaking a shutter" is unreliable. NightWatch detects the
reliable precursors instead, layered so the product works even if one layer is weak:

1. **Person in territory** — the reliable backbone. Each shop draws its own
   territory in the app (no hard-coding):
   - **Area mode:** a polygon (3+ points) around the shop's territory; a person
     whose box center is inside it IS the event.
   - **Line mode:** a 2-point line across the entrance; a person whose center
     crosses it IS the event.
2. **Weapon-in-hand** (Phase 2) — a second model whose box overlaps a person
   inside the zone. Upgrades an alert to HIGH severity. If weak, product still works.
3. **Night window** — alerts only during shop-closed hours (configurable).
4. **Debounce** — threat must persist N consecutive seconds before alerting
   (also suppresses line-mode jitter from a person walking along the line).

## What we are NOT building (yet)

- Mobile app, billing/CRM UI, multi-tenant SaaS dashboard, face recognition.
- Phases 3-5 (PyQt6 UI, license gate, PyInstaller exe) are **DONE**; the exe
  is ~900 MB (YOLO bundled) and launches. The commercial layer (annual,
  device-bound licenses, online validation, SQLite store, Cloud API alerts,
  autostart/tray, RTSP reconnect) is **DONE**. The installer layer (EULA /
  Privacy Policy / Bond acceptance wizard at `installer/nightwatch_installer.py`,
  built to `dist\NightWatchSetup\`, ~90 MB) is **DONE**. Person-only YOLO
  detection + the territory marker (area/line) are **DONE — 103 tests green**.
  Still open: the fine-tuned weapon weights (needs Colab training, paused while
  the user collects data), a field test on a real shop PC + DVR, and lawyer
  review of the legal drafts.
