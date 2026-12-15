import os
from datetime import date, datetime
from typing import Any, Dict, List

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from pymongo import MongoClient

from server.validation import EXPIRES_FORMAT, evaluate_license, sign_key

MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB = os.environ.get("MONGODB_DB", "nightwatch")
LICENSE_SECRET = os.environ.get("LICENSE_SECRET", "nightwatch-demo-secret")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
GRACE_DAYS = int(os.environ.get("GRACE_DAYS", "7"))

app = FastAPI(title="NightWatch License API")
client = MongoClient(MONGODB_URI)
db = client[MONGODB_DB]
licenses = db["licenses"]


class ValidateRequest(BaseModel):
    license_key: str
    device_id: str = ""


class IssueRequest(BaseModel):
    owner: str
    device_id: str = ""
    expires_on: str


def _require_admin(token: str) -> None:
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid admin token")


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/license/validate")
def validate_license_endpoint(req: ValidateRequest) -> Dict[str, Any]:
    record = licenses.find_one({"license_key": req.license_key})
    return evaluate_license(
        record, req.license_key, req.device_id, LICENSE_SECRET, GRACE_DAYS, date.today()
    )


@app.post("/api/v1/admin/license/issue")
def issue_license(req: IssueRequest, x_admin_token: str = Header(default="")) -> Dict[str, Any]:
    _require_admin(x_admin_token)
    try:
        expires = datetime.strptime(req.expires_on, EXPIRES_FORMAT).date()
    except ValueError:
        raise HTTPException(status_code=422, detail="expires_on must be YYYY-MM-DD")
    key = sign_key(req.owner, expires, req.device_id, LICENSE_SECRET)
    licenses.replace_one(
        {"license_key": key},
        {
            "license_key": key,
            "owner": req.owner,
            "device_id": req.device_id,
            "expires_on": expires.isoformat(),
            "status": "active",
            "issued_at": datetime.utcnow().isoformat(),
        },
        upsert=True,
    )
    return {
        "license_key": key,
        "owner": req.owner,
        "device_id": req.device_id,
        "expires_on": expires.isoformat(),
    }


@app.get("/api/v1/admin/licenses")
def list_licenses(x_admin_token: str = Header(default="")) -> List[Dict[str, Any]]:
    _require_admin(x_admin_token)
    return [
        {
            "license_key": item["license_key"],
            "owner": item.get("owner"),
            "device_id": item.get("device_id"),
            "expires_on": item.get("expires_on"),
            "status": item.get("status"),
        }
        for item in licenses.find()
    ]
