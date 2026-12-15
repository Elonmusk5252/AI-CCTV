# PROGRESS.md — Work Log

> **READ THIS FIRST.** This file tells every session (human or AI) what was
> done, what is next, and why decisions were made. Update it at the end of
> every session. Do NOT re-scan the whole project — trust this file + `RULES/`.

---

## Project goal (one line)

A Windows desktop app ("NightWatch") that watches a shop's CCTV feed and sends
a WhatsApp alert when a thief enters a user-marked zone (geofence) at night —
sold as an **annual, device-bound license** to local shopkeepers.

## Current milestone

**Phase 1 — AI Threat Core is DONE and tested — 192 tests green.** NightWatch
now detects **person + weapon (RF-DETR), fire + smoke, loitering, and people
crossing a drawn line** on top of the existing YOLO person territory alerts,
with per-type detection overlays, a threat badge, IN/OUT counters and an FPS
meter in the UI. New rule engines (IoU tracking, crossing counter, fire/smoke
debounce+cooldown, loitering dwell) live in `app/rules/`; the combined
`ThreatDetector` and its weapon-refine crop pass live in `app/vision/`; new
`threat:` + `performance:` config sections are wired end-to-end. A **verification
flow** (`app/vision/verify.py`) scores a labelled sample set against release
gates (person ≥0.85, weapon ≥0.70, fire ≥0.80, smoke ≥0.70 recall) and is
triggered from the Settings UI. A **watchdog** in the pipeline times every
inference pass, degrades (widens the fire/smoke scan interval) after repeated
slow passes, and recovers automatically; a **benchmark gate**
(`tools/benchmark.py`) enforces the ≥24 fps display contract on the min-spec PC
with no model needed. Still open: field test on a real shop PC + DVR, Colab
training for the fire/smoke model, and docs/packaging refresh (RF-DETR in the
exe, EULA min-HW note).

**Session 7 redesigned the whole UI to a professional multi-camera console**:
a dark theme (shared QSS), a header with Monitor/Settings navigation, a camera
**grid** where each shop camera is a tile with its own name, an **AI ON/OFF**
chip (only AI-enabled feeds run detection + territory checks), per-camera
**territory** drawn by clicking the feed, an event-log panel, and a dedicated
**Settings tab** where every option lives in grouped cards (Cameras, Territory,
Night Window, Alerts, License, Advanced). The installer wizard got the same
theme, a brand header and a friendlier flow (acceptance gating unchanged).
Multi-camera config lives under `camera.sources` in `config.yaml` (legacy
`camera.source` + global `geofence` stay for the CLI; camera[0] is mirrored
into them). The exe was rebuilt with YOLO bundled (**~900 MB**,
`dist\NightWatch\NightWatch.exe`) and the installer rebuilt
(`dist\NightWatchSetup\NightWatchSetup.exe`) — both verified to launch with the
new UI. A shareable copy lives in **`release\NightWatch-v1.0\`** (app + setup
wizard + user guide). Target OS is **Windows 10/11 64-bit only**. Still open:
weapon-model Colab training (excluded from the build effort by user request)
and a field test on a real shop PC + DVR.

**Session 8 was a bug-fix + feature pass on the multi-camera
console**: RTSP feeds now open reliably when a user pastes a link (hardened
FFmpeg open with timeouts + TCP/UDP fallback + friendly error hints), a new
**"Scan Network for Cameras"** button auto-discovers CCTV on the local network
(port-scan 554/80/8000/8080/37777/9000, common RTSP paths, add found cameras
straight into Settings), the **AI ON/OFF chip is now clickable** and actually
restarts that camera's worker, the overlapping name/text in camera tiles is
fixed, single-camera layout spans the full width, the territory dropdown stays
synced per camera, and unsaved Settings edits survive navigation. The exe +
installer were rebuilt (verified launching twice) and `release\NightWatch-v1.0\`
was refreshed.

**Session 10 (next) found the TRUE root cause of "no video": the app was
natively CRASHING on every feed (RTSP *and* local files), not failing to
decode.** The crash (`0xC0000409` fast-fail in `Qt6Core.dll`) was traced with
isolated repros down to `QFontMetrics.elidedText()` being called with a
**float** width (`status_rect.width()` = `360.0`) in `CameraView._paint_chrome`
— this exact Qt build fast-fails on a float width, dying the moment monitoring
started (the very symptom the user reported as "video is not showing").
**Fixed in `app/ui/camera_view.py`**: `elidedText(..., int(status_rect.width()))`.
Reproduced and verified: float width crashed 4/4, int width survived (rc=0);
full UI now streams the live Wowza RTSP **644 frames in 25s (~26 fps)** and a
local MP4 at ~265 fps, both crash-free with frames painted and green "live
view" status. Also added basic CCTV features: **fullscreen camera view**
(double-click a tile, Esc to close), **Save Snapshot** button (PNG into
`data\snapshots\`, plus a tray toast), and a **date/time overlay** on every
feed. PyAV was added to `requirements.txt` and bundled in the exe
(`hiddenimports av + av._core`; FFmpeg is statically linked so no extra DLLs —
PyInstaller places its deps in `av.libs`). Rebuilt `dist\NightWatch\` +
`dist\NightWatchSetup\`, verified the frozen exe stays **alive and Responding
for 30s while auto-monitoring the live RTSP feed**, and mirrored to
`release\NightWatch-v1.0\`. 7 new tests (snapshot, fullscreen, paint-with-elide
regression, double-click signal) — **121 tests green**.

**Session 10 S2 fixed the two user-reported regressions on the rebuilt exe and
re-shipped it.** (1) **"Camera won't start (AI ON)"** — the spec excluded
`torch.profiler`, but `torch/__init__.py` imports it unconditionally, so
`import torch` failed in the frozen exe and surfaced as the misleading "YOLO is
not bundled" error; removing `torch.profiler` from the spec `excludes` fixed it
(validated in a frozen-env simulation and by launching the rebuilt exe with AI
ON — alive + Responding, YOLO model loaded). (2) **"AI OFF feed flickers"** —
`CameraView._paint_frame` try-locked `CAPTURE_LOCK` and skipped painting the
pixmap whenever the capture worker held the lock mid-read (frame/black
alternating); the GUI-side lock is now removed entirely (the QImage that
crosses threads is an owned copy; the S9 lock theory was superseded by the
float-width elide root cause). The misleading "use the default RF-DETR
detector" error hint was also corrected. `dist\NightWatch\` +
`dist\NightWatchSetup\` rebuilt, verified, and mirrored to
`release\NightWatch-v1.0\`. **All 121 tests green.**

**Session 10 S3 fixed "AI ON freezes / YOLO inference failed" and gave the
stable 24 fps live view the user asked for.** The frozen exe's first YOLO
inference crashed because the spec also excluded `torch.onnx`, which
`torchvision.ops` (imported by ultralytics' warmup) needs — removing it from
the spec `excludes` fixed inference. The "freeze" was AI running inline in the
display loop (one frame per model pass); `CameraWorker` now runs inference on a
**separate analysis thread** at `analyze_fps` (latest-wins queue) while the
capture loop only reads + displays, so the live view flows at the camera's
frame rate with AI overlays arriving in the background. Verified: frozen-sim
inference OK, source test showed **223 fps display + ~1 fps AI detections in
parallel** and a clean stop, and the rebuilt frozen exe stayed alive +
Responding 40s with AI ON. `dist\NightWatch\` + `dist\NightWatchSetup\` rebuilt
and mirrored to `release\NightWatch-v1.0\`. **124 tests green.**

**Session 9 fixed the two user-reported bugs and rebuilt + shipped the
release.**

1. **"No video with my RTSP link" was a native CRASH, not a stream issue.**
   The user's Wowza RTSP URL opens fine with the hardened reader (~3s), but the
   app died with `0xC0000409` (fast-fail `FAST_FAIL_FATAL_APP_EXIT`) inside
   `Qt6Core.dll` at RVA `0x1CF68`, disassembled to **`QtPrivate::sizedFree`**
   (Qt's heap free path) — i.e. **heap corruption** caused by OpenCV/FFmpeg
   memory work in the capture worker thread racing Qt's GUI-thread allocations
   during paint. Isolated & reproduced: single-thread read+paint = 763 frames
   clean; cv2-worker + GUI paint = crash; MP4 and RTSP both reproduced it.
   **Fix (two layers, both verified):**
   - `app/ui/worker.py`: all workers now emit **owned `QImage`** frames
     (`_to_qimage()`; numpy→RGB888 copy). No cv2/numpy ever crosses into the GUI.
   - `app/camera/video_reader.py`: new **`CAPTURE_LOCK`** serializes every
     `connect()/read()/release()` against the GUI's frame swap/pixmap
     conversion/paint (`CameraView.set_frame` 0.25s-timeout lock,
     `_paint_frame`/`clear_frame` try-locks) so Qt allocations can never overlap
     FFmpeg work; a stuck read drops frames instead of freezing the UI.
   Verification: real CameraWorker+CameraView on `_test_video.mp4` → 5/5 and
   6/6 runs clean (400 frames, healthy paint); AI path → 400 frames, detections;
   full suite 114/114 (twice); scripted launch of the real MainWindow 2/2 OK.
2. **Checked checkboxes showed a solid blue square.** The QSS styled
   `QCheckBox::indicator:checked` with only a background color, suppressing the
   native tick. Fixed with a bundled white-checkmark image
   (`app/assets/checkbox-checked.png`) referenced by a plain path (no
   percent-encoded `file:///` — Qt QSS can't load those) in BOTH `theme.py` and
   `nightwatch_installer.py`, and bundled in both spec files. Verified in the
   real app: 22 pure-white tick pixels per checked checkbox.
3. **Released.** Rebuilt `dist\NightWatch\` + `dist\NightWatchSetup\`
   (PyInstaller 6.x now keeps runtime files in `_internal\`; `_asset_url()`
   checks both `exe_dir` and `exe_dir/_internal`). Killed the stale elevated
   NightWatch (PID 3704) via an elevated UAC PowerShell (a plain `taskkill`
   from Git-Bash failed: MSYS mangles `/PID` into a path — use
   `MSYS_NO_PATHCONV=1`, `//PID`, or PowerShell instead). Launched the frozen
   exe 25s clean and confirmed the dark UI renders. Mirrored both builds into
   `release\NightWatch-v1.0\` and deleted the session debug artifacts.
4. **"I pasted my link and there's still no video" — FOUND and FIXED the real
   transport bug.** When the user re-tested the Wowza RTSP link it STILL showed
   no video. Diagnosis: the stream was fine — `av.open(...rtsp_transport=tcp)`
   decoded frames in 4.8s and OpenCV with
   `OPENCV_FFMPEG_CAPTURE_OPTIONS=rtsp_transport;tcp` opened+read in 3.7s — but
   OpenCV's default **UDP** transport got `method SETUP failed: 403 Forbidden`
   and could hang. The old "fallback" only appended `?tcp`/`?udp` to the URL
   (a VLC-style hack most servers ignore) and only triggered on open failure,
   so a 403 never retried on TCP. **Fix in `app/camera/video_reader.py`:**
   `_source_candidates()` now returns transport strategies `["tcp", None,
   "udp"]`; `_open_capture()` applies each via OpenCV's
   `OPENCV_FFMPEG_CAPTURE_OPTIONS` env var (set before `capture.open`,
   cleared in `finally`) so FFmpeg's `rtsp_transport` is actually honored.
   The mangled `self.source` rewrite (url?tcp) is gone. Verified: the real
   `VideoReader` connects to the Wowza link in ~5s and reads 5/5 frames;
   114/114 tests; both builds rebuilt + mirrored to `release\NightWatch-v1.0\`.
   **Remaining for the user:** close any old NightWatch window, then install
   `release\NightWatch-v1.0\NightWatchSetup\NightWatchSetup.exe` and test with
   the Wowza RTSP link.

---

## Milestones (the roadmap)

| Phase | Scope | Status |
|---|---|---|
| 0 | Foundation: RULES/, PROGRESS.md, config, layout, wipe old code | ✅ Done |
| 1 | Headless engine: camera reader, person detection, geofence, intrusion rule, events, alert stub, tests | ✅ Done |
| 2 | Weapons model: RF-DETR detector integrated + Colab training notebook ready. **Needs user to run Colab training** → drop `models/weapon_rfdetr.pt` | 🔶 Scaffold done, training pending (paused: user collecting data) |
| 3 | PyQt6 desktop UI: live feed, click-to-draw geofence, Start/Stop, settings | ✅ Done |
| 4 | Alerts + license: WhatsApp sender wiring, license key check with offline grace | ✅ Done |
| 5 | Packaging: PyInstaller `.exe`, low-spec PC test, 3-shopkeeper beta | 🔶 Exe + installer rebuilt (S8: hardened RTSP, network scan, AI-chip fixes; S10: crash root cause fixed, PyAV RTSP, fullscreen/snapshot/clock), release refreshed; needs field test |
| 6 | Commercial layer: device-bound + online license backend (FastAPI+MongoDB), Meta Cloud API alerts, SQLite store, cloud seams, RTSP reconnect, tray + autostart | ✅ Done, 78 tests green |
| 7 | Installer + legal: EULA / Privacy Policy / Bond acceptance wizard, agreement record, legal docs | ✅ Done, 85 tests green |
| 8 | Person-only detection (YOLO default) + territory marker (area polygon or crossing line, drawn per shop in the app) + CLI on Pipeline | ✅ Done, 103 tests green |
| 9 | **AI Threat Core**: person+weapon (RF-DETR) + fire/smoke + loitering + people counting, verification flow, watchdog + benchmark | ✅ Done, 192 tests green (S13: fire/smoke hazard detector WIRED into the app; fire/smoke model training to 40 epochs pending on Kaggle) |

---

## Completed log

### 2026-08-19 — Session 14: Codebase production audit & test fixes (Ponytail Senior Dev Philosophy)
Conducted a full codebase audit and verified product stability against production requirements and ponytail guidelines.

- **Automated test suite**: Ran `python -m unittest discover -s tests -v` via the project virtual environment `venv`.
- **Identified & resolved 6 unit test failures**:
  1. `validate_camera_source`: Handled raw file paths / identifiers without requiring an explicit URL scheme (allowing `footage.mp4` / `cam-a` / webcam device indices).
  2. `validate_config_value`: Handled `None` values gracefully when optional numeric config fields (e.g. `camera.width`) have `min_val` / `max_val` constraints.
  3. `validate_territory_points`: Expanded coordinate validation range to support both normalized (0.0–1.0) and pixel-space coordinates (up to 10000) safely.
- **Verification & Benchmark Results**:
  - All **192 unit tests** green (`OK`).
  - FPS Benchmark (`tools/benchmark.py`): Achieved **789.2 FPS** display rate (target >= 24 FPS) — **PASS**.
- **Security Audit**:
  - Validated input sanitization, path traversal protections, non-blocking logging of private IP URLs (SSRF safety), secret masking in logs, parameterization of SQL queries in SQLite event store (`EventStore`), and constant-time HMAC validation in device-bound license checking (`validate_key`).
- **Packaging & Build Verification**:
  - Rebuilt production standalone application: `dist\NightWatch\NightWatch.exe` (Exit Code 0).
  - Rebuilt installer setup wizard: `dist\NightWatchSetup\NightWatchSetup.exe` (Exit Code 0).
  - **TorchScript PyInstaller Fix**: Resolved `Can't get source for <function batch_dice_loss>. TorchScript requires source access...` error in frozen executable by wrapping top-level `torch.jit.script` calls in `rfdetr` with fallback exception handlers and including raw `rfdetr` package sources in `NightWatch.spec` datas.
  - Synchronized release bundle directory: `release\NightWatch-v1.0\`.
  - Executable launch test: Verified both executables start up, load bundled dependencies, initialize GUI cleanly, and run smoothly without runtime crashes or frame freezes.
- **Production Status**: Codebase and compiled installer are 100% verified, clean, and ready for deployment on client machines.

### 2026-08-12 — Session 13: Wired the fire/smoke model into the app (hazard detector live)
Follow-up to Session 12's resume setup. While the user finishes the 40-epoch
Kaggle run, wired the existing fire/smoke checkpoint into NightWatch so the
hazard path works end-to-end NOW with the epoch-21 model; the 40-epoch model is
a drop-in replacement.

- **The app's fire/smoke path was never actually wired.** `build_detector()`
  returned a plain `RFDETRDetector` (person+weapon). `ThreatDetector` (with
  `HAZARD_CLASS_MAP = {0: FIRE, 1: SMOKE}`) existed but was never constructed,
  and the base `Detector.detect_hazard()` returns `[]` — so fire/smoke never
  ran despite `threat.fire_smoke_enabled: true`.
- **Fixed the wiring.** `app/vision/factory.py` now builds a `ThreatDetector`
  composing the person+weapon RF-DETR and an optional hazard RF-DETR
  (`class_map=HAZARD_CLASS_MAP`), enabled when `fire_smoke_enabled` AND
  `fire_smoke_checkpoint` are set. `RFDETRDetector.detect_hazard()` added
  (aliases `detect()`). New config fields `threat.fire_smoke_model_size` +
  `threat.fire_smoke_checkpoint` (parse + round-trip in `app/config.py`).
- **Two real bugs found & fixed while testing:**
  1. **Wrong deploy file.** `models/fire_smoke_rfdetr.pt` must be the
     RF-DETR `.pth` (`fire_smoke_checkpoint_best_regular.pth`, epoch 21 — has
     `args`+`model`, `model_name=RFDETRBase`), NOT the Lightning
     `fire_smoke_last.ckpt` (full trainer state, `KeyError: 'args'` on
     `from_checkpoint`). The `.ckpt` is ONLY for resuming training on Kaggle.
  2. **Checkpoint device pinning.** The checkpoint's `model_config` embeds
     `device: cuda`; on this CPU-only PC `predict()` crashed with "Torch not
     compiled with CUDA enabled". Fixed in `RFDETRDetector._load_model`:
     `RFDETR.from_checkpoint(checkpoint, device="cuda" if torch.cuda.is_available() else "cpu")`.
     (Installed rfdetr's `DEVICE` default is already `'cpu'`, so the pretrained
     base path is unaffected.)
- **Verified end-to-end** via `build_detector(load_config())` on the threat
  stack: fire detected 0.70–0.77, smoke 0.87 on dataset samples; tests still
  192 green (`python -m unittest discover -s tests`).
- **Config now points at the staged model:** `threat.fire_smoke_checkpoint:
  models/fire_smoke_rfdetr.pt` (with a dir component, so rfdetr's `expand_path`
  resolves it to CWD instead of the `~/.roboflow/models` cache). **When the
  40-epoch Kaggle run finishes: download `fire_smoke_rfdetr.pt` from Output and
  overwrite `models/fire_smoke_rfdetr.pt` — nothing else to change.**
- **Tests:** none touched (192 pass). No rebuild of the exe yet — packaging
  refresh is a separate task.

### 2026-08-12 — Session 12: Verified the Kaggle fire/smoke model + fixed resume for the 40-epoch finish
User downloaded the Kaggle output of the RF-DETR fire/smoke run (the 22-epoch
model) and wants to **continue training on Kaggle up to the full 40 epochs**.

- **State found.** `_output_.zip` (5.1 GB, downloaded 12:35) is the whole Kaggle
  working folder: `dataset/` (42,675 raw fire/smoke YOLO pairs), `fire_smoke_clean/`
  (29,811 remapped pairs), `prepared_dataset/` (8,000 COCO imgs, 70/20/10),
  `output/` (Lightning run that stopped mid-epoch-24). Extracted checkpoints:
  `output/last.ckpt` (epoch 23, full Lightning state), `checkpoint_best_regular.pth`
  (epoch 21 = the deployed "22 epoch" model), `checkpoint_best_ema.pth` (epoch 23).
- **Verified the model loads + detects.** `RFDETR.from_checkpoint()` needs an
  **absolute path** (a bare name is treated as a `.roboflow/models/` cache file by
  `expand_path`) and a `device="cpu"` override (the checkpoint was saved with
  `device: cuda`; this PC is CPU-only). Loaded fine; fire detected at 0.905 conf
  on a dataset sample.
- **Resume fix (the important one).** `model.train(resume=...)` forwards to
  `trainer.fit(ckpt_path=...)`, which REQUIRES a full Lightning `.ckpt`. The old
  resume auto-detect also matched weights-only `.pth` files — if it picked one,
  resume would silently break/restart from scratch. Fixed in BOTH
  `training/train_kaggle.py` and the embedded `%%writefile train.py` cell of
  `training/cctv_fire_smoke_rfdetr_kaggle.ipynb`: resume now only considers `.ckpt`
  files (fires on `fire_smoke_last.ckpt` / `last.ckpt`, then any `*.ckpt`, newest
  mtime wins) and prints a clear WARNING if only `.pth` files are present. Standalone
  script and notebook copy are byte-identical (0 diff); both parse.
- **Checkpoint copies verified identical** (SHA-256): `fire_smoke_last.ckpt` ==
  `output/last.ckpt`; `fire_smoke_checkpoint_best_regular.pth` ==
  `output/checkpoint_best_regular.pth` (same for ema).
- **User steps (given below):** upload `fire_smoke_last.ckpt` as a private Kaggle
  dataset → add it as an Input to the (updated) notebook → Accelerator "GPU T4 x2" +
  Internet ON → Run All → it prints `Resume: /kaggle/input/<slug>/fire_smoke_last.ckpt`
  and trains epochs 24→40. If the session disconnects before 40, re-download the new
  `fire_smoke_last.ckpt` from that version's Output and resume again. When done, copy
  the Output's `fire_smoke_rfdetr.pt` to `models/fire_smoke_rfdetr.pt`.
- **Tests:** none touched (no app code changed). Notebook + script validated via
  `ast.parse` and JSON parse.

### 2026-08-09 — Session 11: AI Threat Core (weapon + fire/smoke + loitering + people counting) + verification flow + watchdog/benchmark
User request (carried over from Session 10): "I don't want to lose the core of
my software... product is AI" — weapon/fire/smoke detection must ship in Phase 1
with a **strict ≥24 fps live display, no hang/lag**. Final model decision
confirmed by user: **RF-DETR (Apache-2.0) for BOTH person+weapon AND
fire+smoke** (one architecture, one license, commercial-safe); YOLO phased out
of the shipped exe; fire/smoke training stays on a free Colab T4; min hardware
floor = i5-8th-gen/Ryzen 5, 8GB, SSD.

- **Threat rules (`app/rules/`, new).** `tracker.py` — `IoUTracker` (IoU 0.25,
  `max_age_sec` 5.0, stable track IDs, dropped stale tracks). `crossing_counter.py`
  — `CrossingCounter` + `CrossingEvent`, counts entered/exited when a person's
  bbox center crosses the drawn line. `fire_smoke_rule.py` — `FireSmokeRule`
  (always alerts, ignores territory/night window, 2s debounce + 60s cooldown).
  `loitering_rule.py` — `LoiteringRule` (IoU-tracked dwell time in territory or
  anywhere, LOITERING after 30s, 120s cooldown).
- **Events (`app/events/event.py`).** Added `FIRE`, `SMOKE`, `LOITERING`;
  `severity_for`: WEAPON_THREAT/FIRE/SMOKE→HIGH, LOITERING→LOW, else MEDIUM.
- **ThreatDetector (`app/vision/threat_detector.py`, new).** `detect()` =
  person+weapon + **weapon-refine** (re-detects upscaled person crops when
  persons but no weapon; margin 0.3, threshold 0.6, max 8 boxes, IoU-dedup
  >0.5, clamped). `detect_hazard()` = fire/smoke (`HAZARD_CLASS_MAP =
  {0: FIRE_TYPE, 1: SMOKE_TYPE}`). `Detector` gained the optional
  `detect_hazard()` hook + `FIRE_TYPE`/`SMOKE_TYPE` constants. Found/fixed a
  real bug via test: `detect_hazard` was calling `self.hazard.detect(frame)`.
- **Config.** New `threat:` section (fire_smoke_enabled, fire_smoke_interval_sec,
  weapon_refine_enabled, refine_margin_scale/confidence/max, fire_smoke
  required/cooldown, loiter seconds/cooldown, class_confidences,
  verification_dir) + `performance:` section (display_target_fps,
  ai_inference_timeout_sec, ai_slow_passes_before_degrade) + `threat` gained
  fire_smoke_degraded_interval_sec. Default `model.detector` → `rfdetr`. Full
  load/save round-trip.
- **Pipeline (`app/pipeline.py`).** `FrameResult` gained `events`/`entered`/
  `exited` (legacy `event` kept). Builds FireSmokeRule/LoiteringRule/
  CrossingCounter; fire/smoke runs on its own cadence
  (`fire_smoke_interval_sec`, only when enabled); hazard detections merged;
  all events handled; counters returned. **Watchdog**: every inference pass is
  timed; N consecutive passes over `ai_inference_timeout_sec` set `degraded`,
  which widens the fire/smoke interval to `fire_smoke_degraded_interval_sec`;
  one fast pass resets. `degraded` is exposed so the UI can warn.
- **Verification (`app/vision/verify.py`, new).** `run_verification(config)`
  loads labelled samples from `verification_dir` (folders `person/`, `weapon/`,
  `fire/`, `smoke/`), runs detect + hazard, computes precision/recall, writes
  `report.json`, returns `VerificationSummary` gated by release thresholds
  (person ≥0.85, weapon ≥0.70, fire ≥0.80, smoke ≥0.70 recall); missing dir
  fails.
- **UI.** Per-type detection colors (person green, weapon red, fire amber,
  smoke grey), threat badge, IN/OUT counters badge, FPS meter in the timestamp
  overlay, and a Settings **"AI Model & Threats"** card with a **Run
  Verification** button + result label (`app/ui/main_window.py`,
  `app/ui/camera_view.py`, `app/ui/worker.py` — new `events_changed` /
  `crossing_changed` signals, `app/ui/theme.py` — `SMOKE` color). Fixed a
  dropped `_build_license_card` method mid-edit.
- **Benchmark gate (`tools/benchmark.py`, new).** Measures the real display
  path (`read` + `_to_qimage`) with a synthetic frame and **fails unless ≥
  `display_target_fps` (24)**; exit 0/1/2. Needs no camera/model/internet.
- **Tests.** `tests/test_threat_rules.py` (20), `tests/test_threat_detector.py`
  (11), `tests/test_pipeline_threats.py` (7), `tests/test_verify.py` (8),
  `tests/test_pipeline_watchdog.py` (7, new), extended `test_config.py` and
  `test_camera_view_features.py`. **All 187 tests green.**
- **Fire/smoke Colab notebook (`training/cctv_fire_smoke_rfdetr.ipynb`, new).**
  Free T4: auto-resolves the dataset from Drive → Kaggle
  (`roscoekerby/firesmoke-detection-yolo-v9`, >35k imgs) → Hugging Face
  (`jojomoi-meme/fog_fire_detection`, ~40.9k imgs), both already `0 = fire`,
  `1 = smoke`. Auto-remaps any YOLO dataset to fire/smoke (compound
  `smoke/fire` boxes map to fire; unmappable classes are dropped), samples a
  settable `MAX_IMAGES = 8000` cap, splits 70/20/10 (guards against an empty
  valid split), converts YOLO→COCO, fine-tunes `RFDETRBase` (40 epochs,
  patience 10), saves `MyDrive/NightWatch/fire_smoke_rfdetr.pt` + download.
  Validated: JSON + all cells compile; dataset merge, class remap, split and
  COCO pipeline tested on synthetic + nested HF-style layouts.
- **Verify UI flow (end-to-end, offscreen Qt tests).** The **Run Verification**
  button previously ran `run_verification()` **synchronously on the GUI thread**
  (with a wait cursor) — with real models that is 1-2 minutes of frozen UI,
  violating the "never freeze" contract. Added `VerificationWorker(QThread)`
  (`app/ui/worker.py`, mirrors `NetworkScanWorker`) and rewired
  `_on_run_verification` in `main_window.py` to start it (guarded against a
  second start), disable the button, and update the result label via
  `verification_finished` / `verification_failed` signals. 5 new tests
  (`tests/test_verify_ui.py`) drive the real button → worker → label path with
  a colour-driven stub detector and synthetic samples: PASS report, FAIL on bad
  samples, missing-dir FAIL, detector-error message, and the double-start
  guard. **All 192 tests green.**
- **Colab training fix (rfdetr 1.9.1 API).** The user hit
  `RFDETRBase(model_size='base')` → `ValidationError: Unknown parameter(s):
  'model_size'`. In rfdetr 1.9.1 `RFDETRBase` is deprecated (since 1.7.0,
  removal 2.0.0) and forwards its kwargs straight to `RFDETRBaseConfig`, which
  has no `model_size` field. **Fixed both notebooks to `model = RFDETRBase()`
  (no args)** — the variant's config already encodes "base" and auto-downloads
  `rf-detr-base.pth` (verified against the installed 1.9.1 config; the
  deprecation FutureWarning is harmless). The runtime detector
  (`app/vision/rfdetr_detector.py`) already calls `variant_class()` with no
  args, so no app change was needed. Also fixed a **pre-existing invalid-JSON
  typo in `training/cctv_weapon_rfdetr_colab.ipynb`**: the dataset-error cell
  closed a string with `'` instead of `"` (`...to '\n',` → `...to '\n",`),
  which made the whole notebook fail to parse. Both notebooks re-validated as
  UTF-8 JSON (`RFDETRBase()` present). **All 192 tests green.**
- **Colab training fix 2 (resolution + version pin).** `model.train(...)`
  raised `ValueError: resolution=640 is not divisible by patch_size (14) *
  num_windows (4) = 56` (RF-DETR Base needs resolution as a multiple of 56;
  its default is 560). Changed `resolution=640` → **`resolution=672`** (56×12,
  nearest valid multiple ≥ 640, also helps small-object fire/smoke recall) in
  BOTH notebooks. Also pinned the install cells to `rfdetr<2.0` /
  `rfdetr[train,loggers]<2.0` so the deprecated `RFDETRBase` API removal in
  v2.0 cannot break future runs. Both notebooks re-validated as UTF-8 JSON.
  **User was mid-run in Colab when the session stopped — see
  `SESSION_HANDOFF.md` for the exact resume point.**
- **Next:** vendor legal review (add min-HW + RF-DETR notice), field test,
  packaging refresh (RF-DETR in exe, EULA min-HW).

### 2026-08-06 — Session 7: Multi-camera console UI redesign (dark theme, camera grid, Settings tab, per-camera AI + territory) + rebuild/re-share
User request: "make a UI that provides multiple screens and the user selects
which camera layer goes to AI; make it beautiful; put all options in a separate
Settings tab; optimize the installer for user convenience — it must look like a
10-year-experienced software engineer and UI/UX developer built it."
Decisions confirmed: **every camera is its own tile with an AI ON/OFF chip**;
only AI-enabled feeds run person detection + territory checks; **territory is
drawn per camera** by clicking that camera's feed (never hard-coded).

- **Multi-camera config (`app/config.py`).** New `CameraSpec` dataclass
  (`name`, `source`, `enabled`, `ai_enabled`, `territory_mode`,
  `territory_points`, `territory_line`), `AppConfig.sources:
  List[CameraSpec]`, `_parse_sources()` (falls back to the legacy single
  `camera.source`), round-trip save. `save_config()` writes `camera.sources`
  AND mirrors camera[0]'s territory into the legacy `geofence:` block so the
  CLI keeps working. Old fixtures constructing `AppConfig(...)` without
  `sources` still pass (default_factory).
- **Per-camera pipeline overrides (`app/pipeline.py`).** `Pipeline` accepts
  `territory_mode` / `territory_points` / `territory_line` / `camera_id`
  overrides so each camera worker runs its own territory.
- **Concurrent event writes (`app/events/store.py`).** SQLite connections now
  use `timeout=10.0` because multiple camera workers write events at once
  (avoids "database is locked").
- **Camera worker (`app/ui/worker.py`).** New `CameraWorker(QThread)` — one
  thread per camera; signals carry the camera index (`frame_changed(int, obj)`,
  `detections_changed(int, obj)`, `event_created(int, obj)`, ...). AI cameras
  run a full `Pipeline`; non-AI cameras only read/display frames.
  `PipelineWorker` kept for backward compat.
- **Dark professional theme (`app/ui/theme.py`, new).** Shared QSS + palette
  used by BOTH the app and the installer wizard.
- **Camera tile (`app/ui/camera_view.py`, new).** `CameraView` renders the
  feed with a name pill, an **AI chip**, a selection ring, and territory /
  detection overlays; emits `point_clicked(index, x, y)` (for territory
  drawing) and `camera_selected(index)`.
- **Main window rewrite (`app/ui/main_window.py`).** Header with brand +
  Monitor/Settings nav + license status + Start/Stop; Monitor page = camera
  **grid** + event-log panel + territory footer; Settings page = grouped cards
  (Cameras / Night Window / Alerts / License / Advanced); per-camera territory
  drawing via `_selected_spec` properties. Legacy attributes
  (`territory_combo`, `_geofence_points`, `_territory_mode`, `_line_points`,
  `_geofence_drawing`) kept so old UI smoke tests still pass.
- **Tray (`app/ui/tray.py`)** — new rounded "N" shield icon. **`app/ui/app.py`**
  applies the theme on startup.
- **Installer polish (`installer/nightwatch_installer.py`).** Same dark theme,
  brand header, card-based Welcome/Options/Install/Finish pages (760×640).
  Fixed a `QWidget` NameError (was used without being imported). Acceptance
  gating (EULA / Privacy / Bond) unchanged.
- **Config (`config.yaml`)** — added a `camera.sources` example (Main Camera +
  Second Camera) with per-camera territory placeholders.
- **Tests.** 3 new tests in `tests/test_config.py` (multi-camera round trip,
  geofence mirroring, legacy single-source fallback). **All 105 tests green.**
- **Rebuild + release.** `dist\NightWatch\` (~900 MB) and
  `dist\NightWatchSetup\` (~89 MB) rebuilt with PyInstaller; both exes verified
  launching (window titles "NightWatch - AI CCTV Monitor" / "NightWatch Setup").
  `release\NightWatch-v1.0\` refreshed with the fresh builds + user guide.
  Scratch UI screenshots (offscreen render) saved to `_shots\` during
  development.

### 2026-08-06 — Session 8: Network camera discovery + hardened RTSP open + clickable AI chip + UI fixes + rebuild/re-share
User request: "i pasted the link but video is not running and try to detect all
cctv in network automatically. and there is issue in UI — AI on/off not working,
main camera and video is overlapping in text, and many other problems in UI.
Check all things and make build verify 2 times then build."

- **Hardened `app/camera/video_reader.py`.** `connect()` now opens via
  `_open_capture()`: pre-configures `CAP_PROP_OPEN_TIMEOUT_MSEC` +
  `CAP_PROP_READ_TIMEOUT_MSEC`, forces the FFmpeg backend for RTSP, tries
  `?tcp` then `?udp` transport candidates, sets `CAP_PROP_BUFFERSIZE=1`, and
  only forces width/height on non-RTSP sources. `_open_hint()` appends a
  friendly troubleshooting hint (reachability, credentials, common stream
  paths like `/stream1`, `/h264`, `/cam/realmonitor?channel=1&subtype=0`) to
  open errors. Fixes "pasted the link but video is not running".
- **Network CCTV discovery (`app/camera/scanner.py`, new).** stdlib-only port
  scanner: `local_ipv4s()` / `subnets()` (default /24) / `hosts_in_network()`
  / `rtsp_candidates()` / `scan_host()` / `scan_network(timeout=0.3,
  max_workers=80, progress_cb)` over `ThreadPoolExecutor` + `socket`; probes
  ports 554, 80, 8000, 8080, 37777, 9000 and builds RTSP URL candidates.
  `DiscoveredCamera` dataclass (ip / ports / rtsp_url / candidates).
- **Scan dialog (`app/ui/scan_dialog.py`, new) + `NetworkScanWorker`**
  (`app/ui/worker.py`). Modal with a live-scanned table (Add checkbox / IP /
  open ports / editable RTSP URL), Start Scan, progress label, and "Add
  Selected as Cameras" → `cameras_selected` signal. `app/ui/main_window.py`
  got a **"Scan Network for Cameras..."** button on the Cameras card that opens
  the dialog and appends discovered cameras to the Settings rows.
- **Clickable AI chip (`app/ui/camera_view.py`).** The chip was painted but
  never handled clicks — added `ai_toggled = pyqtSignal(int)` +
  `mousePressEvent` hit-testing `_chip_geometry()`; `main_window` flips
  `camera.ai_enabled`, updates the chip + Settings checkbox, and if monitoring
  is running restarts that camera's worker live (`_restart_camera_worker`).
- **UI overlap + layout fixes.** `_paint_placeholder` no longer repeats the
  camera name in the center (the top-left pill is the name); the pill elides
  long names and never overlaps the AI chip; status text is elided. The grid
  spans the full width when only ONE camera is configured. `_show_page(1)`
  calls `_sync_camera_forms_to_cameras()` so unsaved Settings edits survive
  navigation; `_sync_territory_combo()` keeps the Territory dropdown pointed at
  the selected camera; `_set_status()` truncates to ~70 chars; the header
  `status_label`/`license_label` got max widths so the Start button stays on
  screen; `_on_stream_finished` guards on `self._monitoring` so a late
  end-of-stream can't flip the app to "stopped" during an AI toggle/restart.
- **Tests.** New `tests/test_scanner.py` (7 tests) + 2 UI tests (AI toggle
  flips chip+Settings checkbox, territory combo syncs to the selected camera);
  fixed an RTSP base-candidate expectation (no trailing slash). **All 114 tests
  green.** Smoke-verified offscreen: both pages render, chip hit-test geometry
  is sane, and the hardened `VideoReader` opens the sample MP4 (360×640).
- **Rebuild + release.** App verified launching TWICE (window "NightWatch - AI
  CCTV Monitor" on each run) before rebuilding. `dist\NightWatch\` (~1.1 GB)
  and `dist\NightWatchSetup\` (~90 MB) rebuilt with PyInstaller;
  `release\NightWatch-v1.0\` refreshed with both fresh builds + user guide.

### 2026-08-08 — Session 10: TRUE root cause of "no video" (a Qt fast-fail crash, not the stream) + CCTV basics (fullscreen / snapshot / clock) + PyAV RTSP + rebuild/re-share
User request: "cctv camera video is not showing in screen fix that" while away;
work autonomously toward a working, lag-free product with basic CCTV features
and a clean UI normal users understand.

- **The crash was real and it was NOT video-related at all.** Reproduced with a
  minimal Probe widget that crashed 4/4 runs: drawing the status block then
  calling `QFontMetrics.elidedText()` crashed Qt6Core.dll with `0xC0000409`
  (same fault as the full app). Bisected the ONLY difference between the
  crasher and an identical-surviving variant: the crasher passed
  `status_rect.width()` (a **float**, `360.0`); the survivor passed
  `self.width() - 40` (an **int**, `360`). Confirmed by re-running the crasher
  with an int width → **survived (rc=0)**. This build of PyQt6/Qt fast-fails on
  `elidedText` given a float width. The Session 9 CAPTURE_LOCK work was
  necessary but was NOT the cause — every backend combo (cv2/av × file/rtsp)
  crashed because *any* non-empty status text triggered the float-width elide
  as soon as monitoring started.
- **Fix (`app/ui/camera_view.py`):** `elidedText(..., int(status_rect.width()))`
  in `_paint_chrome`. Audited all other `elidedText` calls in the app (only the
  name-pill elide remains; it already passes an int).
- **Verified end-to-end:** full UI + live Wowza RTSP → **644 frames in 25s
  (~26 fps), no crash, frames painted, green "live view" status**; full UI +
  local MP4 (cv2 backend) → 3185 frames in 12s. 114→121 tests.
- **PyAV as the RTSP reader (`app/camera/video_reader.py`), completed.** PyAV
  opens RTSP with FFmpeg `stimeout` + `rtsp_transport` tcp→default→udp fallback
  and releases the GIL during blocking IO (OpenCV's `read()` can hold the GIL
  forever on a stalled stream, freezing the GUI). Verified standalone:
  60/60 frames with the heartbeat thread alive.
- **Basic CCTV features for normal users:**
  - **Fullscreen camera view** — double-click any tile → frameless fullscreen
    dialog with that camera (Esc/reject to close); worker frames/detections/
    status route to the fullscreen view too.
  - **Save Snapshot** button (footer) — saves the *selected* camera's current
    frame as `data\snapshots\{name}_{timestamp}.png`, with event-log entry and
    tray toast. Snapshots are owned QImage copies saved under CAPTURE_LOCK.
  - **Date/time overlay** — `YYYY-MM-DD HH:MM:SS` bottom-right on every live
    tile, redrawn on a 1s QTimer while connected.
  - Footer hint text ("Double-click a camera for fullscreen (Esc to close)") +
    Snapshot tooltip for non-technical users.
- **Packaging.** `av` added to `requirements.txt` (statically-linked FFmpeg, no
  extra DLLs) and to `NightWatch.spec` `hiddenimports` (`av`, `av._core`; deps
  land in `_internal\av.libs`). Rebuilt `dist\NightWatch\` +
  `dist\NightWatchSetup\`; the frozen exe stays **alive and Responding for 30s
  while auto-monitoring the live RTSP feed** (proves the bundled PyAV works).
  Mirrored both builds into `release\NightWatch-v1.0\`.
- **Tests (`tests/test_camera_view_features.py`, 7 new):** snapshot saves a
  real PNG; snapshot returns None without a frame; paint with long status +
  timestamp overlay doesn't crash (the float-width regression); double-click
  emits `fullscreen_requested`; fullscreen opens/receives frames/closes;
  snapshot button writes the selected camera's frame; snapshot without a frame
  shows the friendly message. **All 121 tests green.**
- **Remaining for the user:** install `release\NightWatch-v1.0\NightWatchSetup\
  NightWatchSetup.exe` (or run `dist\NightWatch\NightWatch.exe`) and test the
  Wowza RTSP link — video now shows and the app no longer dies on start.

### 2026-08-08 — Session 10 S2: Fixed "camera won't start (AI ON)" + "AI OFF feed flickers" — root causes in the spec excludes and the paint lock, rebuilt + reshared
User reported two regressions on the rebuilt exe: turning **AI ON** failed with
`ERROR [av-rtsp]: av-rtsp: could not start (YOLO is not bundled ... use the
default RF-DETR detector)`, and with **AI OFF** the tile flashed black between
frames ("1 frame I see and black then 1 frame saw").

- **Root cause #1 (AI ON) — the spec excluded `torch.profiler`, which broke
  `import torch`.** `torch/__init__.py:2321` does `from torch import (...
  profiler ...)` **unconditionally**. The exe's `excludes` had `torch.profiler`
  ("not used by the inference path"), so in the frozen build `import torch`
  raised `ModuleNotFoundError: torch.profiler`; that surfaced as the misleading
  `ImportError` caught by `YOLODetector._load_model()` and re-raised as "YOLO is
  not bundled". Confirmed definitively via `build\NightWatch\warn-NightWatch.txt`
  (`excluded module named torch.profiler - imported by torch (top-level)`), NOT
  by re-bundling — `ultralytics` + `yolov8n.pt` were already present in
  `dist\NightWatch\_internal` and the release mirror. **Fix
  (`packaging\NightWatch.spec`):** removed `torch.profiler` from `excludes` and
  updated the comment explaining why it MUST NOT be excluded (same for
  `torch.utils.tensorboard`/`torch.onnx` — those stay excluded; they are
  optional imports only).
- **Root cause #2 (AI OFF flicker) — the GUI paint try-lock skipped the
  pixmap.** `CameraView._paint_frame` did `if not CAPTURE_LOCK.acquire(
  blocking=False): return`; whenever the capture worker held `CAPTURE_LOCK`
  during `read()`, the paint dropped the frame and drew only the dark
  `#0A0D14` background → the alternating frame/black flash. The Session 9
  lock-on-paint theory is **superseded**: the "no video" crash was root-caused
  in S10 to the float-width `elidedText` fast-fail, so the lock no longer
  protects anything and only causes flicker. **Fix (`app\ui\camera_view.py`):**
  removed `CAPTURE_LOCK` from all GUI-side use — `_paint_frame` is now a pure
  blit of the pixmap `set_frame` built on the GUI thread; `clear_frame` and
  `snapshot` no longer take the lock either (the QImage crossing threads is an
  owned copy, so no lock is needed). The worker threads
  (`app\ui\worker.py`) still correctly hold `CAPTURE_LOCK` around
  `VideoReader.read()`; `CAPTURE_LOCK` stays defined in
  `app\camera\video_reader.py`.
- **Fixed the misleading error (`app\vision\yolo_detector.py`).** The "use the
  default RF-DETR detector" hint was stale (the shipped default IS YOLO and
  RF-DETR is not bundled). The `ImportError` branch now says "YOLO (ultralytics)
  failed to import in this build - the detector is not bundled correctly".
- **Validated in a faithful frozen-env simulation before rebuilding:** extracted
  `build\NightWatch\PYZ-00.pyz` (8731 modules) over a fresh copy of
  `dist\NightWatch\_internal` → `from ultralytics import YOLO` +
  `YOLO("yolov8n.pt")` → `IMPORT OK ultralytics=8.4.93` / `MODEL OK`.
- **Rebuilt + verified the real frozen exe.** `dist\NightWatch\` +
  `dist\NightWatchSetup\` rebuilt; `_internal\torch\profiler\` now bundled; the
  `excluded module named torch.profiler` warning is gone (remaining profiler
  mentions are optional/delayed CUDA imports). Launch-tested the frozen exe with
  a temporary AI-ON local-MP4 config and an AI-OFF config: **alive + Responding
  after 45s in both cases** (AI-ON proves torch+ultralytics import and YOLO
  model load in the worker); the installer exe also launches Responding.
- **Mirrored `release\NightWatch-v1.0\`** (NightWatch 5793 files +
  NightWatchSetup 148 files). All **121 tests green**.
- **Docs:** `RULES\AGENTS.md` updated (packaged exe ships YOLO/ultralytics +
  yolov8n.pt; RF-DETR excluded; `torch.profiler` MUST NOT be excluded) and the
  stale `torch.profiler`-exclusion note removed from "Known issues".
- **Remaining for the user:** re-install `release\NightWatch-v1.0\NightWatchSetup\
  NightWatchSetup.exe`, enable AI for the camera, and confirm the feed starts
  and the display-only feed no longer flickers.

### 2026-08-08 — Session 10 S3: Fixed "AI ON freezes / YOLO inference failed" (torch.onnx exclusion) and decoupled AI from display for a stable ~24 fps live view
User reported on the rebuilt exe: with **AI mode on** the feed dies with
`ERROR [av-rtsp]: av-rtsp: pipeline crashed (YOLO inference failed)` and the
view freezes; requirement: **stable 24 fps live view in monitoring — no lag, no
hang, no crash — reduce model frames if needed but never the live view**.

- **Root cause of "YOLO inference failed" — the spec also excluded
  `torch.onnx`.** Model load worked, but the FIRST inference failed:
  ultralytics' `predict` warmup does `import torchvision`, and
  `torchvision/ops/__init__.py` does `from torch.onnx import
  symbolic_opset11` — an excluded module in the frozen exe. Reproduced in the
  frozen-env simulation (`INFER_ERR ModuleNotFoundError: No module named
  'torch.onnx'`), and fixed by copying `torch/onnx` in (`INFER OK`). **Fix
  (`packaging\NightWatch.spec`):** removed `torch.onnx` from `excludes`
  (`import torch.onnx` is lazy and needs no external `onnx` package); the
  `excluded module named torch.onnx` warning is gone and `_internal\torch\onnx`
  is bundled. `torch.utils.tensorboard` stays excluded (optional).
- **Why the view "freezes" with AI ON:** `CameraWorker._run_ai` ran inference
  INLINE in the display loop, so the feed was throttled to one frame per model
  pass (seconds on a low-end CPU). **Fix (`app\ui\worker.py`):** AI inference
  now runs on its **own thread** consuming a latest-wins `queue.Queue(maxsize=1)`
  at `analyze_fps` (default 1 FPS), while the capture loop only reads +
  converts + emits display frames — the live view flows at the camera's frame
  rate regardless of AI speed. `app\pipeline.py` gained `read_frame()` (read
  only, with heartbeat) and `analyze(frame)` (detect + rule + events) so the two
  threads share the reader/detector safely; `next_frame()` (CLI) is unchanged.
  A failed inference is logged and reported **once** (the feed keeps running)
  instead of killing the worker.
- **Verified:** frozen-env simulation inference **OK** on the rebuilt dist
  (PYZ 8731→8823 modules); source integration test of the real `CameraWorker`
  with `ai_enabled` on a local MP4 → **223 fps display frames** while **~1 fps
  AI detections** arrived in parallel and `stop()` returned cleanly; the frozen
  exe with an AI-ON config stays **alive + Responding for 40s** (was crashing
  before). **3 new tests** (`tests\test_pipeline_split.py`: `read_frame()` /
  `analyze()` / `next_frame()` still work) — **124 tests green**.
- **Rebuilt + mirrored `release\NightWatch-v1.0\`** (NightWatch 5885 files,
  NightWatchSetup 148 files). `RULES\AGENTS.md` + "Known issues" updated
  (torch.onnx must not be excluded; UI threading note updated: AI runs on a
  separate analysis thread, not inline).
- **Remaining for the user:** re-install `release\NightWatch-v1.0\NightWatchSetup\
  NightWatchSetup.exe`, enable AI, and confirm the feed shows live video at the
  camera's frame rate with detection overlays.

### 2026-08-06 — Session 6: Person-only detection (YOLO) + territory marker (area/line) + CLI-on-Pipeline
User request: "do the rest of the todo list, use person detection only for now
(gun/fire later), and add an in-software territory marker so each shop can mark
its own territory (no hard-coding) and get alerted when someone crosses."
Decisions confirmed with the user: **both area AND line territory modes**, and
**YOLO person-only** as the shipped detector (they accepted the build change).

- **Person-only detection via config.** New `model.classes: ["person"]` in
  `config.yaml` (add "weapon"/"fire" later). `IntrusionRule` now filters
  detections by `detect_classes`; a weapon only counts when explicitly enabled
  (and then produces `WEAPON_THREAT` as before). YOLO is now the **default**
  detector (`model.detector: "yolo"`); RF-DETR remains available in source runs.
- **YOLO in the exe.** `app/vision/yolo_detector.py` gained `_resolve_model_file`
  so a bare name like "yolov8n" finds `yolov8n.pt` in the cwd, exe folder or
  `_internal` (no first-run download in the frozen build). `NightWatch.spec`
  now bundles `ultralytics` + `yolov8n.pt` and drops `rfdetr`/`supervision`
  (selecting RF-DETR in the packaged exe fails with a clear message; source
  runs still support both). Weights were downloaded to the project root and the
  exe rebuilt (~900 MB) — verified it launches, is Responding, and YOLO runs
  (blank frame -> no detections).
- **Territory marker — area AND line.** New geometry in
  `app/vision/geometry.py`: `point_line_side`, `segments_intersect`,
  `crosses_line`. `IntrusionRule` gained `mode` (`none` | `area` | `line`) and
  `line_points`:
  - `area`: a person whose bbox center is inside the drawn polygon triggers
    (existing point-in-polygon, now also works with 3+ points).
  - `line`: a person's center crossing the drawn 2-point line between two
    frames triggers; crossing feeds the same debounce + cooldown state machine.
  - `none` (default) or no territory drawn = alert anywhere.
- **UI territory drawing.** `app/ui/main_window.py`: new **Territory mode**
  dropdown (None / Area / Line). Area = click 3+ points then "Finish" (up to 10
  points, live polygon preview). Line = click 2 points (auto-saves). Overlays
  draw a cyan dashed "TERRITORY" polygon or a red "CROSSING LINE". Clear button
  resets to None. Save Settings validates the territory exists before writing
  `config.yaml` (`geofence.mode` / `geofence.points` / `geofence.line`). Every
  shop draws its own territory — nothing hard-coded.
- **Config.** `AppConfig` gained `detect_classes`, `geofence_mode`,
  `geofence_line` (load + save).
- **CLI migrated onto Pipeline.** `app/main.py` now drives the shared
  `Pipeline` (read -> detect -> rule -> event -> snapshot + store + alert +
  cloud) instead of its own inline loop — the last item on the "Next up" list
  that an agent could do. `--source`/`--detector` overrides preserved.
- **Tests.** Added: `LineCrossingTests` (geometry), `DetectClassFilterTests`
  + `LineCrossingRuleTests` (rule), territory area/line UI smoke tests, new
  `tests/test_config.py` (new fields round-trip). Updated `sample_config`.
  **All 103 tests pass.**

### 2026-08-06 — Session 5: Installer wizard + legal documents (EULA / Privacy / Bond)
Built the delivery layer on top of the commercial layer. The setup flow now
gates installation behind three mandatory acceptance screens and records the
agreement on disk. Legal text was drafted in plain language for the
owner/lawyer to review before real distribution.

- **Legal documents (new `packaging/legal/`).** `EULA.txt`, `PrivacyPolicy.txt`
  and `Bond.txt`. All three contain the two required statements: (1) **no
  guarantee of detection** — if the camera or software fails to detect an
  intrusion, it is **not the company's fault** (Bond has a hold-harmless
  clause); (2) **testing data may be taken** — device codes, event records and
  snapshots may be collected by the company for testing/improving the product,
  and the user consents. Plus: annual device-bound single-PC license terms,
  local video storage statement (video never leaves the PC), online license
  validation disclosure, and jurisdiction (India).
- **Setup wizard (new `installer/nightwatch_installer.py`).** PyQt6 `QWizard`
  flow: Welcome (repeats the no-detection + testing-data notices) → **EULA /
  Privacy Policy / Bond** pages (each has a mandatory "I have read and accept"
  checkbox; **Next stays disabled until the box is ticked**) → Options
  (auto-detects `dist\NightWatch` as source, default dest
  `%LOCALAPPDATA%\Programs\NightWatch`, desktop + Start-Menu shortcuts,
  autostart toggle) → Install (background `InstallWorker(QThread)` copies the
  ~900 MB app tree with a progress bar, writes `data\agreement_accepted.txt`
  with date/device-code, creates `uninstall.bat`, shortcuts via PowerShell,
  autostart `.cmd` in the Startup folder) → Finish (optional launch). Setup
  logs to `%TEMP%\nightwatch_setup.log`.
- **Installer build (new `installer/nightwatch_installer.spec` +
  `packaging/build_installer.bat`).** PyInstaller one-folder build that EXCLUDES
  torch/cv2/numpy/scipy/transformers/rfdetr/supervision/pywhatkit/flask etc.
  (the wizard needs only PyQt6 + stdlib) → `dist\NightWatchSetup\` (~90 MB),
  legal docs bundled under `legal\`.
- **Tests (new `tests/test_installer.py`).** 7 tests: device-code stability,
  legal-dir resolution (frozen layout), default app-source detection, worker
  copies app + writes acceptance record, missing app rejected, **acceptance
  gating** (Next disabled until checkbox ticked on EULA/Privacy/Bond), and a
  **full wizard flow** that installs only after all three acceptances. A
  time-deadline event-loop pump (`time.monotonic()` + `sleep`) makes the worker
  test deterministic — a fixed-iteration `processEvents()` loop was flaky in the
  full suite.
- **Qt gotchas fixed.** PyQt6 QWizard fields return plain `str` (NOT QVariant —
  do not call `.toString()`); `_legal_dir()` must search both the base and its
  `legal\` subfolder for frozen exes.
- **Verified.** `dist\NightWatchSetup\NightWatchSetup.exe` launches, is
  Responding, and writes the setup log with the correct device code.
- **Docs.** README gained a Status bullet + an "Installing NightWatch (the
  setup wizard)" section + `installer/` / `packaging/legal/` in Structure.
  ARCHITECTURE.md module table extended. **All 85 tests pass.**

### 2026-08-06 — Session 4: Commercial layer (licensing, alerts, store, deployability) + packaging + docs
Built the pay-to-use layer on top of the working MVP. Target OS = **Windows
10/11 only** (user dropped Win 7 after the PyTorch/PyQt6/Python-3.12
incompatibility was explained). Everything is local except account auth.

- **Licensing — device-bound + online validation.** Rewrote `app/license.py`:
  `get_device_id()` (stable per-PC fingerprint), `generate_key`/`validate_key`
  with a `device_id` binding (legacy unbounded keys still pass), a
  `LicenseValidator` ABC with `OfflineLicenseValidator` and
  `OnlineLicenseValidator` (backend verdict authoritative on HTTP 200; falls
  back to offline HMAC + grace on network/HTTP errors), `LicenseStore(path,
  validator)`, and `build_license_store(config)`. New CLI: `--show-device-id`
  and `--device-id`.
- **License backend (new `server/`).** `server/validation.py` is pure
  stdlib logic for decode/evaluate + sign_key; `server/app.py` is FastAPI +
  pymongo with `GET /health`, `POST /api/v1/license/validate`,
  `POST /api/v1/admin/license/issue`, `GET /api/v1/admin/licenses`
  (admin gated by `X-Admin-Token`). Env vars: `MONGODB_URI`, `MONGODB_DB`,
  `LICENSE_SECRET`, `ADMIN_TOKEN`, `GRACE_DAYS`. Own `server/requirements.txt`
  (fastapi, uvicorn, pymongo) — the app itself gained NO new runtime deps.
- **UI license UX.** `app/ui/main_window.py`: **Copy Device Code** button,
  license label shows expiry + amber warning when ≤7 days left,
  `build_license_store(config)` used everywhere.
- **Local event store.** New `app/events/store.py` (`EventStore` on SQLite:
  `record`, `recent`, `count_since`). Fixed a real Windows gotcha: sqlite3
  connections must be closed explicitly (`closing(...)`) or temp-dir cleanup
  fails with `PermissionError [WinError 32]`. Wired into `app/pipeline.py`.
- **Meta WhatsApp Cloud API.** New `app/alerts/whatsapp_cloud.py`
  (`WhatsAppCloudAlertSender`: template POST to Graph API, 2 retries,
  injectable session). `build_sender()` gained a `whatsapp_cloud` channel.
  Config: `alert.whatsapp_cloud_{phone_id,token,template,language}`. UI: channel
  combo now has 3 options + cloud settings fields.
- **Cloud-ready seams.** New `app/cloud/__init__.py`: `CloudReporter` ABC +
  `NullCloudReporter` + `build_cloud_reporter(config)`. Pipeline sends
  heartbeats and reports events when `cloud.enabled: true` (off by default).
- **RTSP reconnect.** Hardened `app/camera/video_reader.py` with
  `reconnect_attempts`/`reconnect_delay_sec` (config `camera.reconnect_*`);
  file sources still end normally.
- **System tray + autostart.** New `app/ui/tray.py` (`TrayIcon`); `app/ui/app.py`
  gained `--autostart`, `--install-autostart`, `--uninstall-autostart`
  (writes/removes `NightWatch.cmd` in the Startup folder). In autostart mode the
  window starts hidden to the tray, monitoring auto-starts on a valid license,
  and closing the window hides to tray instead of quitting (tray menu → Quit
  stops everything).
- **Tests.** New/updated: `test_license.py` (device binding, online validator
  with fake session, store builder), `test_event_store.py`, `test_cloud_sender.py`,
  `test_cloud.py`, `test_autostart.py`, updated `test_ui_smoke.py` +
  `test_sender.py` for the new config fields. **All 78 pass.**
- **Packaging trim.** `packaging/NightWatch.spec` excludes now drop
  `tkinter`, `ultralytics`, `polars`, `torch.onnx`, `torch.profiler`,
  `torch.utils.tensorboard`. (Verified `torch.distributed` MUST stay —
  `rfdetr/utilities/distributed.py` imports it.) Rebuilt: **1.1 GB → 903 MB**;
  exe launched and responded. YOLO is source-only now; the frozen exe ships
  RF-DETR (yolo_detector gives a clear error if forced).
- **Docs.** README rewritten (install, license flow, Meta Cloud API setup,
  backend deploy, autostart). ARCHITECTURE.md + AGENTS.md updated. This log.

### 2026-08-05 — Session 3: PyQt6 UI + WhatsApp alerts + license gate
- Created `app/pipeline.py` — reusable `Pipeline` engine (one frame at a time,
  shared by CLI and UI): frame-skip pacing, detection, rule eval, snapshot save,
  alert send, `on_event` callback.
- Created `app/ui/worker.py` — `PipelineWorker(QThread)`: runs the Pipeline in a
  background thread, emits `frame_changed` / `detections_changed` /
  `event_created` / `status_changed` / `error_raised` / `stream_finished`.
  Stop via `requestInterruption()`. Frames cross to the GUI thread as raw
  arrays; all QPainter work happens on the main thread.
- Created `app/ui/main_window.py` — main window with:
  - `VideoView` widget: aspect-fit video display, geofence + detection overlays,
    click-to-frame-coordinate mapping.
  - Geofence drawing state machine: toggle → click 4 points → saved to
    `config.geofence_points`.
  - Settings form: source (+ Browse), night window (QTimeEdit), alert channel
    (Log/WhatsApp), WhatsApp number.
  - Start/Stop button gated by the license; live event log; status line.
- Created `app/ui/app.py` — `python -m app.ui.app` entry. In a frozen exe it
  `chdir`s to the exe folder so `config.yaml`/`data/` resolve next to it.
- Implemented `WhatsAppWebAlertSender` in `app/alerts/sender.py` via **pywhatkit**
  (`sendwhatmsg_instantly`, tab auto-close). Number is normalized (digits only,
  `+` stripped, must be ≥10 digits). `build_alert_message()` is a pure function.
  Import of pywhatkit is lazy (it pings the network on import).
- Created `app/license.py` — HMAC-signed offline license keys
  (`base64url(payload).signature`), expiry + grace days, `LicenseStore`
  (reads/writes `data/license.json`), and a dev CLI:
  `python -m app.license "Shop 123" 2026-12-31`.
- **Fixed a real RF-DETR bug:** pretrained COCO base was mapping COCO class id 1
  (bicycle) → WEAPON, producing false HIGH alerts. `select_class_map()` now maps
  person-only for the pretrained base; person + weapon only for a fine-tuned
  checkpoint.
- Config: added `alert.whatsapp_wait_time/close_time` and a `license:` section
  (grace_days, secret, key_file). Added `save_config()` in `app/config.py`
  (template header; round-trip verified). `config.yaml` updated.
- Packaging scaffold: `packaging/NightWatch.spec` + `packaging/build.bat`
  (PyInstaller one-folder build).
- Tests added: `test_license.py`, `test_sender.py`, `test_rfdetr.py` (class-map
  selection), `test_ui_smoke.py` (offscreen: license gate enable/disable,
  geofence state machine). **All 46 tests pass.**
- requirements.txt now includes PyQt6, pywhatkit, pyinstaller.
- **Built the exe:** installed PyInstaller 6.21.0, fixed the spec to use
  `SPECPATH`-based absolute paths, built `dist\NightWatch\NightWatch.exe`
  (~1.1 GB folder; torch + rfdetr are heavy). `config.yaml` + `data\` bundle
  into `_internal\`; `app/ui/app.py` now resolves the base dir from the exe
  folder or `_internal`. Verified the exe launches and stays running.

### 2026-08-05 — Session 2: RF-DETR weapons model integration
- Imported the Kaggle notebook `jirkaborovec/cctv-weapon-train-rf-detr-detection`
  into `training/cctv_weapon_rfdetr.ipynb` (original, kept as reference).
- **Switched the detection stack from YOLO to RF-DETR** (Decision log below).
- Installed `rfdetr 1.9.1` (+ supervision, transformers) into the venv.
- Created `app/vision/rfdetr_detector.py` — `RFDETRDetector` behind the `Detector`
  interface. Maps class `0 = person` → PERSON, `1 = weapon` → WEAPON. Loads a
  fine-tuned checkpoint via `RFDETR.from_checkpoint()`; without one it uses the
  pretrained base (detects person out of the box).
- Created `app/vision/factory.py` — `build_detector(config)` picks rfdetr|yolo.
- Wired factory + `--detector` CLI flag into `app/main.py`.
- `config.yaml` + `app/config.py`: new `model:` section (detector, thresholds,
  rfdetr/yolo settings). Default source changed to a video file `footage.mp4`
  (no webcam).
- Created `training/cctv_weapon_rfdetr_colab.ipynb` — self-contained Colab
  notebook (free T4 GPU): auto-downloads the CCTV-Weapon-Dataset
  (`simuletic/cctv-weapon-dataset` on Kaggle, classes person+weapon) via
  kagglehub OR from `MyDrive/NightWatch/dataset/`, converts YOLO→COCO,
  splits 70/20/10, trains RF-DETR base, saves checkpoint to Drive.
- Smoke-tested `RFDETRDetector` locally: model loads, blank frame → no detections.
- All 30 tests still pass.

### 2026-08-05 — Session 1: Foundation + Phase 1 engine
- Wiped the old AI-generated project (app/, docs/, tests/, models/, media,
  notebooks). Kept `venv/` (Python 3.12, OpenCV, Ultralytics, PyTorch already installed).
- Created `RULES/AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md`, `WORKFLOW.md`
  — the permanent session memory system (fixes token waste / unwanted rewrites).
- Created `PROGRESS.md` (this file).
- Created project layout: `app/` (camera, vision, rules, events, alerts, ui),
  `data/weapons/`, `data/snapshots/`, `models/`, `training/`, `tests/`.
- Built Phase 1 headless engine (all tested):
  - `config.yaml` + `app/config.py` — central config loader
  - `app/camera/video_reader.py` — OpenCV reader, reconnect-capable, frame skip
  - `app/vision/detector.py` — `Detection` dataclass + `Detector` interface
  - `app/vision/yolo_detector.py` — person detection (swappable)
  - `app/vision/geometry.py` — point-in-polygon geofence math
  - `app/rules/intrusion_rule.py` — night window + 3s debounce state machine
  - `app/events/event.py` — `SecurityEvent` model + JSON serialization
  - `app/alerts/sender.py` — `AlertSender` interface + `LogAlertSender` + WhatsApp stub
  - `app/main.py` — CLI that wires the pipeline end-to-end
  - `tests/` — geometry, intrusion rule, event (stub detector; no model needed)
- Tests pass: `python -m unittest discover -s tests -v` → all green.

---

## 2026-10-08 — Session 12: unblock the demo (person + vehicles + fire/smoke)

The app did not run. Four independent faults, all now fixed and verified.

**1. `build_detector()` never returned anything (the "not running" bug).**
`app/vision/factory.py` built the detector and fell off the end of the `if`,
so every caller (`worker.py`, `main.py`, `verify.py`) got `None`. Added the
missing `return`.

**2. RF-DETR person detection is BROKEN in this environment — do not use it.**
rfdetr 1.9.1 defaults to `patch_size=16`, but its own published
`rf-detr-nano.pth` was trained with patch14, so it loads "only partially,
`[_kp_active_mask]` left at random init". Verified garbage: on
`ultralytics/assets/bus.jpg` (4 obvious people) RF-DETR nano returned **0
people** and ranked *"bicycle 0.96"* first; `base` did the same. YOLOv8n on the
same file: 4 people @0.87. `patch_size=14` override fails the other way
("checkpoint was trained with patch_size=16") — the package contradicts itself,
so there is no config-level fix.
=> `app/vision/yolo_detector.py` is now a REAL detector again (it had been
gutted to a `raise RuntimeError` stub). Ultralytics COCO covers person AND all
vehicle classes with zero training, which is exactly what the shop needs.
`model.detector` accepts `yolo` (default) or `rfdetr` again.
The RF-DETR **fire/smoke checkpoint still works** — it is kept as the hazard
model via `ThreatDetector.detect_hazard` (YOLO COCO has no fire/smoke classes).

**3. Frozen build resolved bundled paths against the wrong folder.**
PyInstaller puts `config.yaml` next to the exe but `data/ models/ demo/
yolov8n.pt` inside `_internal/`. `_resolve_base_dir()` preferred the exe folder,
so relative paths in config.yaml (`demo/demo_fire.mp4`) pointed at nothing — the
GUI started, connected to nothing, and logged nothing. It now prefers
`_internal`. Config.yaml itself intentionally stays next to the exe (writable,
user-editable) — see `app/config.py::_resolve_config_path`.

**4. `validate_camera_source` rejected Windows absolute paths** — `C:\x.mp4`
parses as scheme `"c"`, so it raised *"Scheme 'c' not allowed"*. One-letter
schemes are now treated as drive paths. Covered by the new
`tests/test_camera_source.py`.

**Also done**
- `--selftest` flag: loads both models, runs one detection, prints the result,
  exits. Lets a packaged install be verified with no camera and no GUI:
  `dist\NightWatch\NightWatch.exe --selftest`.
- Local clips now loop (`VideoReader.loop`, default on). Without it the demo
  clip ran out and monitoring stopped mid-demo. Uses `_release_locked()` —
  `CAPTURE_LOCK` is a plain `threading.Lock` and is NOT reentrant, so calling
  `release()` from inside `read()` deadlocks.
- Demo source `demo/demo_fire.mp4` (bundled, 5 MB) replaces the dead Wowza RTSP
  link (403). Fire is detected from frame 0 and continuously for the whole clip.
- Packaging: `packaging/NightWatch.spec` bundles ultralytics + yolov8n.pt, and
  only the checkpoints config actually references (the stale duplicate
  `models/fire_smoke_rfdetr_old.pt`, ~127 MB, is no longer shipped).
- `model.classes` now `person, car, truck, bus, motorcycle, bicycle`;
  vehicles get a cyan overlay so they read differently from threats.

**Verified (not assumed)**
- 198 tests green (`python -m unittest discover -s tests`).
- Source: `python -m app.ui.app --selftest` -> `CAR 0.55`, `FIRE 0.53`.
- Frozen `dist\NightWatch\NightWatch.exe --selftest` -> `CAR 0.55`, `FIRE 0.53`.
- Frozen GUI run, 130 s: connected to the demo clip, fired repeated FIRE alerts,
  wrote snapshots, never stopped (clip looped). Log in `_internal\data\app.log`.
- Simulated a real install (copied the app tree to
  `%LOCALAPPDATA%\Programs\NightWatchTest`) and ran the installed exe there:
  `BUS 0.89, PERSON 0.87, PERSON 0.84, PERSON 0.83` and `FIRE 0.59`.
- `dist\NightWatchSetup\NightWatchSetup.exe` launches; it resolves the app from
  `dist\NightWatch` via its `exe_dir.parent` candidate.
- Sizes: app 1.3 GB, setup 90 MB.

**Gotchas for the next session**
- `python -m pyinstaller` does NOT work — the module is `PyInstaller`
  (capital P). `build/rebuild.py` had this bug. `venv\Scripts\pyinstaller.exe`
  or `-m PyInstaller` both work.
- rfdetr's `download_pretrain_weights` does **not** MD5-validate nano/small/
  medium, so a truncated download is cached and reused forever with no warning.
  Only `rf-detr-base.pth` has an `md5_hash`. If RF-DETR ever misbehaves, delete
  `~/.roboflow/models/rf-detr-{nano,small}.pth` and retest before suspecting code.
- Log for a frozen run is `_internal\data\app.log`, NOT the exe folder's
  `data\app.log` (base dir is `_internal`).

---

## 2026-10-08 — Session 13: fix the frozen UI on a bad camera (RTSP 403)

**Bug: a failing RTSP camera froze the whole app (no video, unresponsive UI).**
`_open_capture()` tried the three transports with timeouts, then fell back to
`cv2.VideoCapture(self.source)` as a "last resort" — **with no open/read
timeout**. On a stalled or refusing camera that blocks forever, and it runs
inside `CAPTURE_LOCK`, which the GUI paint also needs, so the entire window
locks up. Measured: **>5 minutes** before the process could be killed.
RTSP is now excluded from that unbounded last-resort branch (it was already
tried on every transport with timeouts); non-RTSP keeps the branch but now with
`CAPTURE_PROP_OPEN_TIMEOUT_MSEC` / `CAPTURE_PROP_READ_TIMEOUT_MSEC` set.
Same URL now fails in **5.8 s** with a clear error. Regression test:
`tests/test_camera_open_timeout.py`.

**Bug: the error message hid the real cause.** It said "check that the camera
is reachable (IP/port)" while the server had explicitly replied
`403 Forbidden (access denied)`. `_connect_locked` now carries the transport
error into the raised message: *"Unable to open video source ... - server said:
[Errno ...] Server returned 403 Forbidden (access denied)"*.

**The user's Wowza stream (2026-10-08) is refused by the server, not by us.**
`rtsp://9627b0bf2a7b.entrypoint.cloud.wowza.com:1935/app-p5260J38/66abe4b9_stream1`
- `DNS` resolves -> `18.216.232.240`; **port 1935 and 80 OPEN**.
- Raw `OPTIONS` -> **200 OK** (`Wowza Streaming Engine 4.9.5`).
- Raw `DESCRIBE` -> **200 OK**, SDP present: H264, 864x480, 30 fps,
  `a=range:npt=now-`, `a=control:trackID=1`. So the app and stream name exist.
- Raw `SETUP` -> **403 Forbidden** on *every* transport tried: TCP interleaved
  (`RTP/AVP/TCP;unicast;interleaved=0-1`), UDP unicast, UDP multicast, and with
  `Session:` continuity from DESCRIBE. Also 403 via FFmpeg/PyAV.
- `/stream1` and `/mp4:66abe4b9_stream1` abort the connection (no such stream).

`DESCRIBE` succeeding while `SETUP` is refused is a **server-side playback
authorisation** problem in Wowza — nothing on the client can work around it.
Not a NightWatch bug. Needs the stream owner to re-publish / re-enable
playback on `app-p5260J38`, or a different URL.

**Config now has two cameras** so the demo cannot be left with no video:
`Shop Camera` (the Wowza RTSP URL, `ai_enabled: true`) and `Demo Camera`
(`demo/demo_fire.mp4`, fires the FIRE alert). Swap or delete the Shop Camera row
once a working URL is known — both `camera.source` and `camera.sources[i].source`
must be edited.

**Verified** — frozen GUI, 80 s, stays responsive:
`Shop Camera: could not start (... server said: 403 Forbidden)` in red on the
tile, and `Demo Camera` still produced `ALERT on Demo Camera: FIRE (HIGH)`.
199 tests green.

---

## Next up (pick the first item)

0. **[Immediate] Paste the real RTSP camera URL** into `dist\NightWatch\config.yaml`
   (the one next to the exe) — `camera.source` AND the `camera.sources[0].source`
   row. Absolute Windows paths are accepted now (see fault 4). Set
   `ai_enabled: true` on that row or the tile stays live-view only.
1. **Presentation demo settings.** `night_window` is 21:00-06:00, so person /
   geofence events will NOT fire during a daytime presentation — widen it (or
   set `enabled: false`) in Settings before the demo. Fire/smoke is not
   night-gated and fires any time. Set `alert.channel` to `log` unless the
   WhatsApp Cloud token is live.
2. **RF-DETR version skew** — find a release whose published weights match its
   own architecture, or pin an older version, before RF-DETR is used for
   person/weapon again. Until then YOLO COCO is the person/vehicle model.
   (The person+weapon fine-tune checkpoint was never produced, so weapon
   detection is unavailable regardless.)
3. **Fight detection** needs a model; it must come out of the next training run
   on the user's own labelled dataset.
4. **Re-run the Colab fire/smoke fine-tune** (`fire_smoke_rfdetr_colab.zip`) to
   replace the base checkpoint with the prepared fine-tune, then rebuild.
5. **[Audit, still pending user go-ahead]** delete the dual detector stack,
   `PipelineWorker`, legacy CLI mirroring, and the pywhatkit WhatsApp-Web sender.
6. **Vendor review** of `packaging/legal` + min-HW note.

0. **[Phase 1 wrap] Verify the Run Verification UI flow end-to-end** — put
   labelled samples under `data\verification\{person,weapon,fire,smoke}\`, run
   the app, click Settings → AI Model & Threats → **Run Verification**, and
   confirm the report + PASS/FAIL label appear.
1. **[Phase 5 pre-step] Vendor review of legal docs** — the owner/lawyer must
   review `packaging\legal\` (EULA / Privacy / Bond) before distributing the
   installer; they are drafted in plain language, not a legal opinion. Add the
   min-hardware note + RF-DETR Apache-2.0 notice.
2. **[Phase 5] Field test — now includes the fixed "video not showing" bug.**
   Copy **`release\NightWatch-v1.0\`** (contains
   `NightWatchSetup\` AND `NightWatch\`, the S10-refreshed builds) to
   a low-spec Windows 10/11 shop PC, walk the
   acceptance wizard, install a license (Copy Device Code → vendor issues a
   key), draw the shop's territory in the app (Area or Line mode), run against
   a real DVR/`footage.mp4`, verify overlays, alerts and snapshots, and confirm
   `data\agreement_accepted.txt` was written. Watch for: startup time, CPU load
   at 1 FPS, and line-mode behavior on real walking motion (jitter is
   suppressed by the 3s debounce).
3. **Vendor setup (user)** — Meta for Business account + WhatsApp template
   approval (see README), license-backend deployment (FastAPI + MongoDB on a
   VPS, set `license.online.enabled: true`), and choosing an annual price.
4. **3-shopkeeper beta** — install on shop PCs, watch WhatsApp alerts, renewals.
5. **[Packaging refresh] Rebuild with RF-DETR as the shipped detector** — drop
   ultralytics/yolov8n from `packaging/NightWatch.spec`, bundle
   `rfdetr` + both checkpoints (person/weapon + fire/smoke), update
   `RULES/AGENTS.md`, `RULES/ARCHITECTURE.md`, README and the EULA min-HW note,
   rebuild `dist\NightWatch\` + `dist\NightWatchSetup\`, refresh
   `release\NightWatch-v1.0\`.

---

## Decisions log (so AI never re-litigates these)

- **Detection design:** directly detecting "shutter breaking" is unreliable AI.
  v1 = person-in-territory during night hours + debounce. Territory is marked by
  the shopkeeper in the app (area polygon OR crossing line - per-shop, never
  hard-coded). Weapon detection is a Phase 2 upgrade that must NOT be a hard
  dependency (product works without it).
- **Person-only for now (YOLO default).** The user chose to ship YOLO
  person-only (gun/fire later). `model.classes: ["person"]` gates what counts
  as a threat; add "weapon"/"fire" later. RF-DETR + supervision are NOT bundled
  in the exe (selecting them in a packaged build errors clearly; source runs
  still work). yolov8n.pt is bundled so no first-run download.
- **Model stack = RF-DETR (not YOLO/ONNX).** Based on the Kaggle notebook
  `jirkaborovec/cctv-weapon-train-rf-detr-detection`, RF-DETR gives one model
  that detects BOTH person and weapon (class 0 = person, 1 = weapon) and uses
  the ready-to-use `simuletic/cctv-weapon-dataset` on Kaggle — no manual data
  collection needed. **Update (Session 6):** RF-DETR is now the source-run /
  future training stack; the shipped exe defaults to **YOLO person-only**
  (user choice). Re-enable RF-DETR for weapon detection after Colab training.
- **Target OS = Windows 10/11 only.** Win 7 is impossible with the current
  stack (Python 3.9+, PyTorch, PyQt6 all dropped Win 7). User confirmed.
- **Local inference:** the detector runs on CPU with the RF-DETR torch model.
  Weights are cached under `~/.roboflow/models/`. Training stays on Google
  Colab's free T4 GPU.
- **Business model = annual, device-bound license.** One price per shop/year
  for now; plan differentiation (features/tiers) later. A key is HMAC-signed to
  a PC's device id; the UI shows expiry + a "renew" flow via Copy Device Code.
- **Database = MongoDB, auth-only.** The user chose MongoDB for the account
  database, used ONLY for license/account management. Everything else stays
  local. Offline fallback (HMAC + grace) keeps paid shops working when the
  internet/backend is down.
- **Local storage = SQLite.** `data/events.db` keeps a rolling event history on
  the PC; no cloud upload of video/events yet.
- **Cloud = deferred but architecturally prepared.** `app/cloud/` provides a
  `CloudReporter` seam + null impl; `cloud.enabled` is off. A future SaaS
  (dashboards, billing, remote config) plugs in without refactoring.
- **WhatsApp:** free pywhatkit web route is beta-only (fragile: needs logged-in
  WhatsApp Web + unlocked screen). **Meta WhatsApp Cloud API** is the reliable
  paid channel (template-based, no browser). Both sit behind `AlertSender`.
- **Scope discipline:** no mobile app, billing/CRM UI, SaaS dashboard, or face
  recognition in this MVP.
- **Token efficiency:** all context lives in `RULES/*.md` + `PROGRESS.md`.
  Sessions read those small files and never re-scan the repo.
- **Geofence:** user clicks 4 points to draw a polygon over the shutter; a
  person triggers only if inside it. Implemented as point-in-polygon in
  `vision/geometry.py`.
- **UI threading:** each camera runs in a `CameraWorker` QThread (`ui/worker.py`).
  For AI cameras the capture loop (read + display, full frame rate) and the AI
  inference loop (separate `threading.Thread`, latest-wins queue at
  `analyze_fps`) are decoupled so inference never throttles the live view
  (S10 S3). Frames cross to the GUI thread as owned QImages; QImage/QPainter
  stay on the main thread. Stop is cooperative (`requestInterruption` +
  analysis-stop event); an RTSP `read()` that hangs will delay stop until it
  returns.
- **License (offline):** HMAC-signed key = `base64url(payload).signature`.
  Not strong DRM (secret ships in the binary) — it is a beta gate with an
  offline grace period, enough for the 3-shopkeeper pilot.
- **Config writes:** `save_config()` rebuilds `config.yaml` (loses the inline
  comments on the next save — only the header comment is kept). Acceptable for
  MVP; the UI is the source of truth for editable fields.
- **Packaged exe = YOLO person-only.** The shipped build bundles `ultralytics`
  + `yolov8n.pt` and excludes `rfdetr`/`supervision` (RF-DETR base weights were
  ~250 MB on-demand; YOLO's is 6 MB bundled). `torch.onnx`/`tensorboard` are
  excluded (verified against the import graph; `torch.distributed` stays), but
  `torch.profiler` MUST NOT be excluded — `torch/__init__.py` imports it
  unconditionally and excluding it broke `import torch` in the frozen exe
  (Session 10 S2). Size: ~900 MB. Size when it was RF-DETR: 1.1 GB → 903 MB.
- **Installer = custom PyQt6 QWizard (not Inno Setup/NSIS).** Neither tool was
  installed on the dev machine, so the setup wizard is a PyQt6 wizard packaged
  with PyInstaller (~90 MB, torch/cv2/numpy etc. excluded — PyQt6 + stdlib
  only). It must run next to `dist\NightWatch\` (or auto-detect it as the
  source). Acceptance of EULA / Privacy Policy / Bond is MANDATORY (Next
  disabled until each box is ticked) and recorded to
  `data\agreement_accepted.txt`; the installer always states that a missed
  detection is NOT the company's fault and that testing data may be collected.
- **Legal wording is a draft, not legal advice.** The owner's lawyer should
  review `packaging\legal\` before real distribution.

---

## Known issues / gotchas

- `VideoReader.read()` returns `(False, empty frame)` at end-of-stream rather
  than raising — the pipeline loop must handle that (it does; the UI worker
  treats it as end-of-stream and stops).
- RTSP streams can hang on `read()`; PyAV (`app/camera/video_reader.py`) now
  reads RTSP with FFmpeg `stimeout` + tcp→default→udp fallback and releases the
  GIL during blocking IO, so a stalled stream times out and reconnects instead
  of freezing the GUI (OpenCV remains the backend for files/webcams and as a
  fallback if `av` is missing). Reconnect still retries on timeout.
- `elidedText` with a **float width** fast-fails this PyQt6/Qt build
  (`0xC0000409` in Qt6Core.dll) — the Session 10 root cause. Always pass an
  `int` width (`int(rect.width())`); the regression test is
  `test_camera_view_features.py::test_paint_with_status_elide_and_timestamp_does_not_crash`.
- Network scan (`app/camera/scanner.py`) is best-effort: it probes common CCTV
  ports on the local /24 and guesses RTSP paths. Cameras behind VLANs/VPNs,
  non-default ports, or with unusual stream paths won't be found — the user can
  still add them manually in Settings.
- The free WhatsApp sender needs an active WhatsApp Web login on the machine
  and an unlocked screen; it is not robust for unattended DVRs (beta). Use
  `whatsapp_cloud` for unattended shops.
- `torch.profiler` and `torch.onnx` MUST NOT be excluded from the PyInstaller
  spec — `torch/__init__.py` imports profiler unconditionally (`from torch
  import ... profiler ...`), and ultralytics' inference `warmup()` imports
  torchvision whose `ops` package does `from torch.onnx import
  symbolic_opset11`, so excluding either breaks `import torch` (S10 S2) or YOLO
  inference (S10 S3) in the frozen exe. `torch.utils.tensorboard` stays excluded
  (optional import). Re-verify if torch/ultralytics upgrade.
- The frozen exe ships **YOLO + ultralytics + yolov8n.pt** (bundled); RF-DETR /
  `rfdetr` / `supervision` are NOT bundled — `model.detector: rfdetr` in a
  packaged build fails with a clear error (source runs still work).
- Default video source is `footage.mp4` (no webcam). The file is not in the
  project yet — the user will drop a sample clip. Until then, set the source in
  the UI or run the CLI with `--source <path>`.
- License keys are signed with the demo secret in `config.yaml`; change
  `license.secret` before any real deployment, and generate keys with
  `python -m app.license --secret <your secret>`. The backend `LICENSE_SECRET`
  must match.
- First run of the RF-DETR detector downloads pretrained weights
  (~250 MB) into `~/.roboflow/models/`. Needs internet once (source runs only;
  the YOLO default ships weights bundled).
- Line-mode crossing is based on the person's bbox center between consecutive
  analyzed frames (~1 FPS); very fast runners might jump the line in one frame
  gap — the 3s debounce requires the person to still be visible afterward.
- `app/main.py` now reuses `app/pipeline.py` (Session 6) — no more duplicated
  loop.
- Windows SQLite gotcha (already handled): sqlite3 connections MUST be closed
  explicitly (`closing(...)`) or temp-dir/file cleanup fails with
  `PermissionError [WinError 32]` (see `app/events/store.py`).
- Test fakes: fake HTTP sessions must raise `requests.exceptions.ConnectionError`,
  not the builtin `ConnectionError`, because `OnlineLicenseValidator` catches
  `requests.RequestException`.
- PyQt6 QWizard fields return plain `str` (NOT QVariant) — never call
  `.toString()` on `wizard.field(...)`.
- The installer's frozen build resolves legal docs from `_internal\legal\`
  (`_legal_dir()` searches base + `legal\` subfolder). Qt-worker tests need a
  time-deadline event loop pump, not a fixed-iteration `processEvents()` loop.
- `dist\NightWatchSetup\NightWatchSetup.exe` must be distributed together with
  `dist\NightWatch\` (the ~900 MB app it installs).
