# NightWatch

A Windows desktop app that watches a shop's CCTV feed and alerts the shopkeeper
on WhatsApp when a thief enters a user-marked zone (the **geofence**) at night.

Built for low-end Windows PCs (Windows 10/11, 64-bit): AI runs 100% locally on
CPU. GPU is only used in Google Colab for training the model.

> **Read `RULES/AGENTS.md` and `PROGRESS.md` before working on this project.**
> They tell every session exactly what was done and what starts next — no
> re-scanning the whole repo, no accidental rewrites.

## Status

- Headless engine, **YOLO person detection** (default, bundled), PyQt6 desktop UI — done and tested.
- **Multi-camera console UI**: each camera is a tile in a grid with its own
  clickable **AI ON/OFF** chip — toggling it live restarts that camera's worker
  (only AI-enabled feeds run person detection + territory checks). All options
  live in a dedicated **Settings tab** (grouped cards). Config via
  `camera.sources` in `config.yaml` (legacy `camera.source` + global
  `geofence` still work for the CLI).
- **Network camera discovery**: the **"Scan Network for Cameras..."** button in
  Settings probes the local network (common CCTV ports 554/80/8000/8080/37777/9000)
  and lists any cameras found with an editable RTSP URL — tick the ones you want
  and they are added as camera rows.
- **Hardened RTSP links**: pasted RTSP links open with timeouts + TCP/UDP
  fallback and show a friendly troubleshooting hint if the stream can't be
  reached. RTSP is tried **over TCP first** (some servers, e.g. Wowza, reject
  UDP with a 403) with UDP as the last resort — common stream paths like
  `/stream1` or `/h264` are also tried automatically.
- **Crash-free live view (v1.0 refresh)**: a native heap-corruption crash when a
  camera stream was running was fixed — workers now hand the UI **owned QImage
  frames** (no cv2/numpy in the GUI) and all FFmpeg/OpenCV work is serialized
  against the frame paint with a capture lock, so a slow/stuck stream drops
  frames instead of crashing or freezing the app.
- **Checked checkboxes show a white tick** (was a solid blue square) in both
  the app and the installer wizard.
- **Territory marker drawn in the app per camera** (Area polygon or crossing
  Line; never hard-coded) — alerts fire when a person enters/crosses it at night.
- Alerts: **Meta WhatsApp Cloud API** (reliable, paid) + free WhatsApp Web beta + log channel.
- Licensing: **annual, device-bound keys** validated online against an account
  database (FastAPI + MongoDB) with an offline HMAC fallback + grace period.
- Local **SQLite event store**, RTSP auto-reconnect, **system tray + autostart**.
- An **installer wizard** (`NightWatchSetup`) shows the End User License
  Agreement, Privacy Policy, and Bond / Undertaking — installation only proceeds
  after the user accepts all three.
- The app builds to **~900 MB** (`dist\NightWatch\NightWatch.exe`) and the
  installer to ~89 MB (`dist\NightWatchSetup\`) — a ready-to-share copy lives
  in `release\NightWatch-v1.0\` (app + setup wizard + user guide) and was
  refreshed with the Session 9 fixes (crash-free live view + checkbox ticks).
- Prebuilt release bundles, training archives, and sample videos are excluded
  from the Git source tree; distribute the release ZIP separately through
  GitHub Releases.
- The weapon model still needs its Colab training run — see `PROGRESS.md`.

## Installing NightWatch (the setup wizard)

Run `release\NightWatch-v1.0\NightWatchSetup\NightWatchSetup.exe` (it must sit
next to the `NightWatch\` app folder). The wizard walks through:

1. **Welcome** — summary and important notices.
2. **End User License Agreement** — must be accepted.
3. **Privacy Policy** — must be accepted.
4. **Bond / Undertaking of the User** — must be accepted.
5. **Install options** — destination folder, desktop / Start Menu shortcuts,
   optional autostart at logon.
6. **Install** — copies the app, creates shortcuts, records your acceptance.
7. **Finish** — optional immediate launch.

The **Next** button stays disabled on each agreement page until the user ticks
"I have read and accept this agreement", so nothing installs without explicit
acceptance. The accepted agreements are recorded locally in
`data\agreement_accepted.txt` inside the installation folder.

Key legal points (full text in `packaging\legal\`):

- **No guarantee of detection.** If the camera or the software fails to detect
  an intrusion, it is NOT the company's fault and the company is not liable for
  any resulting loss.
- **For testing purposes, data may be taken.** During installation, testing, or
  beta use, usage data, event records, device codes, and snapshots may be
  collected by the company to improve the product.
- Annual, one-PC license; no warranty; liability limited as described in the EULA.

Build the installer yourself with `packaging\build_installer.bat`.

## Structure

```
RULES/          # session memory: AGENTS, ARCHITECTURE, CODING_STANDARDS, WORKFLOW
PROGRESS.md     # the work log — what's done, what's next, decisions
app/
  main.py           # CLI entry, wires the pipeline
  pipeline.py       # reusable engine (one frame at a time) shared by CLI + UI
  config.py         # loads/saves config.yaml
  license.py        # device-id, online/offline validators, LicenseStore factory
  camera/           # video reader (RTSP/file/webcam, reconnect, 1 FPS skip)
  vision/           # Detector interface, YOLO detector (default), RF-DETR (source only)
  rules/            # intrusion rule (territory area/line + night window + debounce)
  events/           # SecurityEvent model + SQLite EventStore (store.py)
  alerts/           # AlertSender + log + WhatsApp Web + Meta Cloud (whatsapp_cloud.py)
  cloud/            # CloudReporter seam (reserved for the future online service)
  ui/               # PyQt6 app: app.py, main_window.py, camera_view.py, worker.py, tray.py, theme.py
server/             # license backend: FastAPI + MongoDB (validation.py, app.py)
installer/          # setup wizard (PyQt6): EULA/Privacy/Bond acceptance + install
packaging/          # PyInstaller specs + build.bat + build_installer.bat
packaging/legal/    # EULA.txt, PrivacyPolicy.txt, Bond.txt (shown by the wizard)
data/snapshots/     # evidence captures (git-ignored)
data/license.json   # stored license key (git-ignored)
data/events.db      # local SQLite event history (git-ignored)
models/             # trained weights (git-ignored)
training/           # Colab training notebooks (RF-DETR weapon model)
_archive/           # training data + old build artifacts (not needed to run)
tests/              # unit tests (no model / camera / internet needed)
```

## Setup

App (Windows 10/11, 64-bit, Python 3.11+):

```powershell
Copy-Item config.example.yaml config.yaml
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Keep camera URLs and service credentials in your local `config.yaml` or the
environment variables `NIGHTWATCH_LICENSE_SECRET` and
`NIGHTWATCH_WHATSAPP_TOKEN`; `config.yaml` is ignored by Git.

License backend (a VPS or any always-on machine):

```bash
pip install -r server/requirements.txt
```

## Run

Desktop UI (recommended):

```bash
python -m app.ui.app
```

Headless CLI:

```bash
python -m app.main --source footage.mp4       # a video file (default source)
python -m app.main --source 0                 # laptop webcam
python -m app.main --source "rtsp://user:pass@camera-ip"
```

Press `Ctrl+C` to stop the CLI.

### First run of the UI

1. **Install a license.** Open the app, click **Copy Device Code** (a stable
   per-PC code), and send it to the vendor together with the payment. Paste the
   returned key via **Enter License Key**.
2. **Monitor page.** Every configured camera appears as a tile in the grid.
   Use each tile's **AI** chip to choose which cameras get AI analysis — only
   AI-enabled feeds run person detection + territory checks; the rest are live
   view only. Click a tile to select it (its name shows in the header).
3. **Settings tab.** Add/edit camera sources, names, and per-camera AI toggles
   in the **Cameras** card — or click **"Scan Network for Cameras..."** to
   auto-discover CCTV on the local network (it lists open ports + an editable
   RTSP URL per camera; tick the ones you want and they are added as rows).
   Set the alert channel + WhatsApp number (with country code, e.g.
   `+9198xxxxxxxx`) in **Alerts**, the monitoring hours in **Night Window**, and
   enter/renew your license in **License**.
4. **Territory (per camera).** Select a camera in the Monitor grid, then draw
   its territory so you only get alerts for YOUR area — nothing is hard-coded:
   - **Area**: set **Territory mode** to **Area**, click 3+ points around your
     territory on that camera's feed, press **Finish**, then **Save Settings**.
     Alerts fire when a person enters that area at night.
   - **Line**: set it to **Line** and click 2 points across the entrance.
     Alerts fire when a person crosses that line.
   - **None**: alerts for any person on that camera's feed.
   - **Clear Territory** removes the marking.
5. Press **Start Monitoring** in the header.

### Autostart (run at login, minimized to tray)

```bash
python -m app.ui.app --install-autostart   # one-time setup
python -m app.ui.app --uninstall-autostart # undo
```

The startup entry launches the app hidden to the system tray with monitoring
started automatically. Close the window to hide it to the tray (monitoring
keeps running); use the tray menu's **Quit** to fully exit.

## Licensing & renewals (annual, device-bound)

- A license key is signed with the **device code** of one PC — it will not work
  on another machine. Generate keys with:
  `python -m app.license --show-device-id` (print a PC's code) and
  `python -m app.license "Shop 123" 2027-12-31 --device-id ABCDEF12`
  (issue a key for that device).
- When `license.online.enabled: true`, the app validates the key against the
  license backend each run (authoritative for revocations). If the backend is
  unreachable it falls back to the local HMAC check, so a paid shop keeps
  working offline for `license.grace_days` past expiry.
- **Renewal flow:** the UI shows "expires in N days"; the shopkeeper copies the
  device code, pays the renewal, the vendor issues a new key with a later
  expiry (same device code), and the shopkeeper pastes it. Expired keys get a
  7-day grace period.

## Alert channels

| Channel | How it sends | When to use |
|---|---|---|
| `log` | event log / console only | testing |
| `whatsapp` | free pywhatkit web automation (needs logged-in WhatsApp Web, unlocked screen) | beta only |
| `whatsapp_cloud` | paid Meta WhatsApp Cloud API (reliable, template-based) | recommended |

### Meta WhatsApp Cloud API setup (one-time, vendor side)

1. Create a **Meta for Business** account and a business app
   (https://developers.facebook.com → Create App → type *Business*).
2. In the app dashboard, add **WhatsApp** → *Get started*, add your phone
   number as the business phone number (a dedicated line or a service number).
3. Add WhatsApp as a product and open **API Setup** to see the
   **phone_number_id** (used as `whatsapp_cloud_phone_id`).
4. Create and submit a **template** named e.g. `nightwatch_alert` with a body
   like `Alert: {{1}} at {{2}}.` (use the parameter placeholders) — it needs
   Meta approval. Its name goes in `whatsapp_cloud_template`.
5. Generate a **permanent access token** (System User with `whatsapp_business_messaging`
   permission) — put it in `whatsapp_cloud_token`.
6. Enter the three values in the app's settings form (or `config.yaml`) and set
   the channel to `whatsapp_cloud`.

## License backend (deployment)

`server/` is a FastAPI app backed by MongoDB that stores customers and issues /
validates / revokes license keys.

```bash
cd server
set MONGODB_URI=mongodb://...
set MONGODB_DB=nightwatch
set LICENSE_SECRET=<same secret as config.yaml>
set ADMIN_TOKEN=<random string>
uvicorn app:app --host 0.0.0.0 --port 8000
```

Endpoints:

- `GET /health` — liveness.
- `POST /api/v1/license/validate` — body `{"license_key", "device_id"}`; used by the app.
- `GET /api/v1/admin/licenses` — list customers (header `X-Admin-Token`).
- `POST /api/v1/admin/license/issue` — body `{"owner", "expires_on", "device_id"}`
  issues a signed key.

Point `license.online.endpoint` at this server and set `license.online.enabled: true`.

## Test

```bash
python -m unittest discover -s tests -v
```

## Packaging

```bash
packaging\build.bat
```

Builds `dist\NightWatch\NightWatch.exe` (~900 MB) with PyInstaller. The exe must
run from its own folder (it resolves `config.yaml` and `data\` next to the
executable). RTSP sources auto-reconnect (`camera.reconnect_attempts` /
`reconnect_delay_sec` in `config.yaml`).

## Training the weapon model

1. Open `training/cctv_weapon_rfdetr_colab.ipynb` in Google Colab
   (**Runtime → Change runtime type → T4 GPU**).
2. Run all cells — it downloads the **CCTV-Weapon-Dataset**
   (`simuletic/cctv-weapon-dataset`, classes `person` + `weapon`) and
   fine-tunes RF-DETR. Needs a `kaggle.json`, or upload the dataset folder to
   `MyDrive/NightWatch/dataset/`.
3. Put the downloaded checkpoint at `models/weapon_rfdetr.pt`, then set
   `model.detector: rfdetr`, `model.rfdetr.checkpoint`, and add `"weapon"` to
   `model.classes` in `config.yaml`.

Person detection works out of the box with the bundled YOLO model — the
trained checkpoint only adds weapon detection (and then requires RF-DETR).

## Pipeline

```
Camera (RTSP) → 1 FPS → YOLO (person, CPU) → Territory check (area or line)
→ Night window → 3s debounce → SecurityEvent → SQLite store + WhatsApp alert
```
