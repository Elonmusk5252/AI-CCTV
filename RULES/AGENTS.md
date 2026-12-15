# AGENTS.md — Master Rules (READ THIS FIRST)

This project is **NightWatch**: a Windows desktop app that watches a shop's CCTV
feed and alerts the shopkeeper on WhatsApp when a thief enters a marked zone
(the "geofence") at night.

This file exists to prevent wasted work and token waste across AI sessions.

---

## 1. Before touching ANY code, ALWAYS read, in this order

1. `RULES/AGENTS.md` (this file)
2. `RULES/ARCHITECTURE.md`
3. `RULES/CODING_STANDARDS.md`
4. `RULES/WORKFLOW.md`
5. `PROGRESS.md` — the work log. **This tells you what was done and what starts next.**

Do NOT re-scan the entire project. These 5 small files contain the full context.

---

## 2. The #1 rule: DO NOT CHANGE CODE OUTSIDE YOUR TASK

- Each session works on **ONE task** only. Read `PROGRESS.md` to find it.
- **Never** refactor, rename, or "improve" working code that is not part of the task.
- **Never** restructure the project layout.
- **Never** touch a file that doesn't need touching — every edit costs tokens and risk.
- If a task says "build X", build X and stop. Do not "also clean up Y".

---

## 3. What you MUST do before starting a task

1. Confirm the task in `PROGRESS.md` -> "Next up".
2. State your plan in a few lines BEFORE writing code.
3. Implement the smallest correct solution.
4. Run the tests (`python -m unittest discover -s tests -v`).
5. Update `PROGRESS.md` when the task is done.

---

## 4. When you MAY ask the user

- Changing architecture or module boundaries
- Adding a new dependency (must justify why)
- Changing the tech stack
- Deleting working features
- Anything ambiguous — ask instead of guessing

---

## 5. Absolute "never" list

- Never rewrite the whole project "to make it cleaner".
- Never add dependencies without a reason and this file's approval.
- Never fake test results or claim something works without running it.
- Never commit secrets, license keys, or RTSP credentials.
- Never create `__pycache__` clutter or commit generated files.
- Never use emojis in code or docs.

---

## 6. Product reality check

- Target user: local Indian shopkeepers. Low-end Windows PCs (Windows 10/11
  64-bit ONLY — no Windows 7 support). English UI.
- Runs 100% locally on CPU (PyTorch RF-DETR). GPU only used in Google Colab for training.
- **Business model: annual, device-bound licenses.** Keys are signed per PC;
  paid accounts are managed in a MongoDB backend (FastAPI) and validated online
  with an offline HMAC fallback + grace. MongoDB is used ONLY for account/auth —
  all camera data stays on the PC.
- Events are stored locally in SQLite; cloud reporting is a reserved seam
  (`app/cloud/`, NullCloudReporter today) — do not build the cloud service yet.
- Alerts: **Meta WhatsApp Cloud API** is the reliable paid channel; the free
  pywhatkit web channel is beta only.
- The packaged exe ships YOLO only (~900 MB) — the default detector.
  ultralytics + yolov8n.pt ARE bundled; RF-DETR/rfdetr/supervision are excluded
  (selecting RF-DETR in a packaged build fails with a clear message; source runs
  still work). torch.profiler and torch.onnx MUST NOT be excluded from the spec:
  torch imports profiler unconditionally (breaks `import torch`), and
  ultralytics' inference warmup imports torchvision whose ops import
  torch.onnx (breaks YOLO inference).
- We are NOT building: a mobile app, billing/CRM UI, multi-tenant SaaS, a full
  dashboard, or face recognition.
