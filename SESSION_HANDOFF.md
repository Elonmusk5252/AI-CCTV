# SESSION HANDOFF - resume point (2026-10-08)

Read `RULES/AGENTS.md` + `PROGRESS.md` first. Sessions 12 and 13 are written up
in `PROGRESS.md` under "2026-10-08". This file is the short version.

## Where we are right now

**The app RUNS and both builds work.** 199 tests green. The demo is unblocked
except for one thing that is not a code problem (see "Blocker" below).

Fixed this session (all verified, not assumed):

1. `app/vision/factory.py` - `build_detector()` never returned the detector
   (fell off the end of the `if`), so every caller got `None`. This was THE
   "project not running" bug.
2. **RF-DETR person detection is broken in this venv.** rfdetr 1.9.1 defaults to
   `patch_size=16` but its own published `rf-detr-nano.pth` is patch14, so it
   loads partially (`_kp_active_mask` left random). On `bus.jpg` it found **0
   people** and ranked *"bicycle 0.96"* first. YOLOv8n: 4 people @0.87. There is
   no config-level fix - the package contradicts itself. So
   `app/vision/yolo_detector.py` is a REAL detector again and is now the
   person+vehicle model. RF-DETR is kept ONLY for fire/smoke (its fine-tune
   checkpoint does work).
3. Frozen builds resolved bundled paths against the exe folder while PyInstaller
   put `data/ models/ demo/ yolov8n.pt` in `_internal/`. `_resolve_base_dir()`
   now prefers `_internal`. `config.yaml` intentionally stays next to the exe.
4. A failing RTSP camera froze the entire UI - `_open_capture()` had an
   unbounded `cv2.VideoCapture(source)` last-resort branch inside
   `CAPTURE_LOCK`. Now RTSP is excluded from it. **5+ min hang -> 5.8 s clean
   failure.**
5. `validate_camera_source` rejected `C:\x.mp4` (drive letter parses as scheme
   `"c"`).
6. `--selftest` flag added: loads both models, runs one detection, exits. Use it
   to verify any packaged build with no camera. It runs on
   `demo/person_check.mp4` (bundled, 20 frames of the standard COCO test image)
   so it proves person detection is really working regardless of camera state:
   `SELFTEST models=OK ... detect=[('BUS',0.89),('PERSON',0.87),...] hazard=[('FIRE',0.59)]`
   It prints a WARNING line if no PERSON is found.

## Verified working (commands anyone can repeat)

```bash
venv\Scripts\python.exe -m unittest discover -s tests        # 199 OK
dist\NightWatch\NightWatch.exe --selftest                    # BUS 0.89, PERSON 0.87, FIRE 0.59
```

Installed-copy test (copied the app tree to `%LOCALAPPDATA%\Programs\...` and ran
it there): `BUS 0.89, PERSON 0.87/0.84/0.83`, `FIRE 0.59`.

Builds (must be run from the project root):
```bash
venv\Scripts\python.exe -m PyInstaller packaging\NightWatch.spec --noconfirm
venv\Scripts\python.exe -m PyInstaller installer\nightwatch_installer.spec --noconfirm
```
`python -m pyinstaller` does NOT work - the module is `PyInstaller` (capital P).
`build/rebuild.py` had this bug.

## BLOCKER for the demo - the user's RTSP stream is refused by the server

`rtsp://9627b0bf2a7b.entrypoint.cloud.wowza.com:1935/app-p5260J38/66abe4b9_stream1`

- DNS -> `18.216.232.240`; ports 1935 + 80 OPEN.
- Raw `OPTIONS` -> **200 OK** (Wowza Streaming Engine 4.9.5).
- Raw `DESCRIBE` -> **200 OK**, SDP: H264 864x480 30fps, `a=range:npt=now-`.
- Raw `SETUP` -> **403 Forbidden** on TCP interleaved, UDP unicast, UDP
  multicast, and with `Session:` continuity. Same via FFmpeg/PyAV.

`DESCRIBE` OK + `SETUP` refused = **server-side playback authorisation**. Not
fixable client-side. The user must get the stream owner to re-publish /
re-enable playback on `app-p5260J38`, or supply a different URL. `/stream1` and
`/mp4:66abe4b9_stream1` abort the connection (no such stream).

## Config as it stands

`packaging/default/config.yaml` is the **shipping** config (clean: no dev paths,
blank token, relative `demo/demo_fire.mp4`). The project-root `config.yaml` is
the **live dev** config and is deliberately NOT shipped - it still has two camera
rows (Shop Camera = the Wowza RTSP URL, Demo Camera = the clip). Swap the RTSP
URL there for local dev; it will not affect customers.

## Sharing / distribution (answer verified this session)

**The installer alone does NOT work.** `NightWatchSetup.exe` is not
self-contained - it copies the sibling `NightWatch\` folder at install time. With
only the setup folder present, `_default_app_source()` resolves a path with no
`NightWatch.exe`, `isComplete()` returns False, Next is disabled and the page
shows a red "Setup files not found..." banner.

**Send ONE file: `release\NightWatch-v1.0.zip` (567 MB).** Recipient extracts it
and runs `NightWatchSetup\NightWatchSetup.exe`. The `NightWatch\` folder must stay
beside it - do not move the setup exe out.

`packaging\build_release.bat` builds that bundle (assembles both folders, then
zips) and fails loudly if either exe is missing.

**Verified end to end from the zip on a clean path** (`C:\friendtest`):
auto-detected the app folder, installed in 19.7 s, `--selftest` ->
`BUS 0.89, PERSON 0.87/0.84/0.83`, shortcuts created on Desktop + Start Menu,
`data\agreement_accepted.txt` written.

Note: a friend's machine is slower and this is a 1.3 GB app - first install is
not instant. Windows Defender may also scan the whole tree.

## 2026-10-08 - Session 14: installer errors + options page

Fixed the install failure and rebuilt the page. **Three real defects found:**

1. **Install died with `PermissionError [WinError 32]` when NightWatch was
   already running** - its own files were locked. Worse, `rmtree(...,
   ignore_errors=True)` swallowed the cause, so the user got an opaque error
   about a random file deep in `_internal/`. Now `stop_running_app()` closes any
   running instance before copying (verified: reinstall while running goes from
   FAIL to OK in 17 s), and rmtree/copy failures raise a message naming the
   locked file and telling the user to close the tray icon.

2. **The shipped config carried the build machine's paths AND a live WhatsApp
   token** (`whatsapp_cloud_token: cyhf14-...` in the root `config.yaml`, which
   the spec bundled). Customers would have received the developer's camera URLs
   and an API token. New shipping config `packaging/default/config.yaml`: blank
   token, relative demo path. `packaging/NightWatch.spec` now **asserts at build
   time** that the shipped config has no token and no `Users/DELL` path.
   **The user should rotate that WhatsApp token.**

3. **`_internal/config.yaml` was a DIRECTORY, not a file.** PyInstaller treats a
   datas target as a directory, so `(src, "config.yaml")` created
   `_internal/config.yaml/default_config.yaml`. The app's first-run copy then
   failed silently and `touch()` produced a **0-byte config**, which
   `yaml.safe_load` reads as `{}` - so the app ran on defaults with no camera and
   no hazard model, and reported no error anywhere. Fixed by keeping the source
   file named `config.yaml` and targeting `"."`.

Also: `threat.class_confidences` was parsed, round-tripped and shown in the UI but
**never applied to anything**. Now wired into `FireSmokeRule` as per-class
confidence floors. **Left at `{}` on purpose** - measured: the current fire/smoke
checkpoint scores 0.61 on a plain street scene (an orange bus) and only
0.55-0.76 on real fire, so the distributions overlap and any floor high enough to
kill the false positive also kills real detections (verified: both 0.75 and 0.65
silently stopped real fire alerts). A threshold cannot fix this; only the
fine-tune can.

`--selftest` now always uses the bundled `demo/person_check.mp4` (never
`config.source`), so it verifies the models instead of whatever camera happens to
be configured.

**Verified:** 209 tests green. Fresh install 21 s; reinstall-with-app-running
17 s (was FAIL); installed app bootstraps a 3332-byte config; installed
`--selftest` -> `BUS 0.89, PERSON 0.87/0.84/0.83`; installed GUI run connects and
fires `ALERT on Demo Camera: FIRE (HIGH)`.

To swap in a working URL, edit BOTH `camera.source` and the matching
`camera.sources[i].source` in `dist\NightWatch\config.yaml` - **no rebuild
needed.** Set `ai_enabled: true` or the tile stays live-view only.

## Next session - pick in this order

1. **Get a working camera URL** and swap it in. Then verify:
   `NightWatch.exe --selftest`, plus a normal GUI run.
2. **Presentation settings.** `night_window` is 21:00-06:00, so person/geofence
   events will NOT fire in a daytime demo - widen it or disable it. Fire/smoke
   is not night-gated. `alert.channel` is `log` unless the WhatsApp Cloud token
   is live.
3. **Model honesty for the demo:** person + vehicles + fire/smoke work.
   **Weapon and fight detection have no model at all** - do not claim them.
   The person+weapon RF-DETR fine-tune checkpoint was never produced.
4. **Next training run on the user's own labelled dataset** - this is where
   fight (and weapon) detection comes from. **It is also the only real fix for
   the fire/smoke false positive** (0.61 on a street scene) - the current
   checkpoint is the un-finetuned base. Existing prep:
   `videos/data/{yolo,rfdetr}` (fire/smoke, 217 train / 54 val),
   `tools/prepare_fire_smoke.py`, `tools/make_coco.py`,
   `fire_smoke_rfdetr_colab.zip`.
   Until then, do NOT demo the fire model against footage containing orange or
   warm-coloured vehicles - it will false-alarm.
5. **RF-DETR version skew** - find a release whose published weights match its
   own architecture before using RF-DETR for person/weapon again.
6. Re-run the Colab fire/smoke fine-tune to replace the base checkpoint with the
   prepared fine-tune, then rebuild.
7. Pending user go-ahead (audit, nothing to do yet): delete the dual detector
   stack, `PipelineWorker`, legacy CLI mirroring, pywhatkit WhatsApp-Web sender.

## Gotchas that will bite again

- rfdetr does **not** MD5-validate `rf-detr-{nano,small,medium}.pth`, so a
  truncated download is cached and reused forever with no warning. Only
  `rf-detr-base.pth` has a hash. Delete `~/.roboflow/models/rf-detr-*.pth` and
  retest before suspecting your own code.
- `CAPTURE_LOCK` in `app/camera/video_reader.py` is a plain `threading.Lock` and
  is **NOT reentrant** - never call `release()` from inside `read()`; use
  `_release_locked()`.
- Frozen run log is `_internal\data\app.log`, NOT the exe folder's.
- Local clips loop (`VideoReader.loop`, default on) so monitoring never stops.
- `models/fire_smoke_rfdetr_old.pt` (~127 MB) is a stale duplicate and is NOT
  bundled any more. Safe to delete from `_archive/` if disk space is wanted.

## Useful numbers

- app `dist\NightWatch\` = 1.3 GB; setup `dist\NightWatchSetup\` = 125 MB.
- CPU inference: YOLOv8n person+vehicles ~0.2-0.3 s/frame; RF-DETR fire/smoke
  ~1.5-5 s/frame on `fire_smoke_interval_sec` (3 s).
- Demo clip has fire from frame 0 and continuously for its whole length.