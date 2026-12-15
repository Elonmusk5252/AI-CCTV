# NightWatch — Master License Key (Owner Use Only)

> [!CAUTION]
> **Keep this file private. Never share or commit to a public repo.**
> This key works on **any device** with no expiry (valid until 2099-12-31).

---

## How to enter the key

1. Open NightWatch
2. Go to **Settings → License**
3. Click **"Enter License Key"**
4. Copy the key below and paste it → click OK

---

## Master Key

```
eyJvd25lciI6ICJOaWdodFdhdGNoIE1hc3RlciIsICJleHBpcmVzX29uIjogIjIwOTktMTItMzEiLCAiZGV2aWNlX2lkIjogIiJ9.7a360fc22fa8eccafb23678a6036d429a3899fbb09420421db4060df30405a61
```

---

## Key Details

| Field       | Value                    |
|-------------|--------------------------|
| Owner       | NightWatch Master        |
| Expires     | 2099-12-31 (lifetime)    |
| Device lock | None (any machine)       |
| Secret used | `test-secret` (config.yaml `license.secret`) |

---

## Generating keys for customers

Run from the project root (venv active):

```powershell
venv\Scripts\python.exe -m app.license "Shop Name" 2026-12-31 --secret test-secret
# To bind to a specific device:
venv\Scripts\python.exe -m app.license "Shop Name" 2026-12-31 --secret test-secret --device-id ABCD1234
# To get a device ID from any running machine: Settings → License → Copy Device Code
```

---

> Generated: 2026-08-20 | Secret: `test-secret` (set in `config.yaml → license.secret`)
