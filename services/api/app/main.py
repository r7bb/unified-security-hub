"""Unified Security Hub REST API and webhook receiver (runs on EC2 behind the ALB)."""

import logging
import os
import tempfile
import urllib.error
import urllib.request
import uuid
from typing import Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from ush_core.safe_zip import UnsafeArchiveError, validate_zip
from ush_core.targets import UnsafeTargetError, new_verification_token, validate_target_url, verification_url
from ush_core.webhook import verify_github_signature

from . import github, store
from .config import secret, settings

log = logging.getLogger("ush.api")
app = FastAPI(title="Unified Security Hub", version="0.1.0")

ScanTypeName = Literal["sast", "pentest"]
PR_ACTIONS = {"opened", "synchronize", "reopened"}


# ---------- auth (MVP: one shared API key from SSM; replace with Cognito later, D6) ----------

def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = secret(settings.api_key_param) if settings.api_key_param else ""
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="invalid API key")


# ---------- models ----------

class ScanRequest(BaseModel):
    project: str = Field(min_length=1, max_length=100, pattern=r"^[\w.\-/]+$")
    branch: str = Field(default="main", min_length=1, max_length=200)
    scan_types: list[ScanTypeName] = Field(min_length=1)
    target_id: str | None = None
    requester: str = Field(min_length=1, max_length=200)


class TargetRequest(BaseModel):
    base_url: str
    owner: str = Field(min_length=1, max_length=200)


class SuppressRequest(BaseModel):
    project: str
    branch: str
    fingerprint: str
    reason: str = Field(min_length=5, max_length=500)
    requester: str


# ---------- health ----------

@app.get("/health")
def health():
    return {"status": "ok"}


# ---------- scans ----------

@app.post("/api/scans", dependencies=[Depends(require_api_key)], status_code=201)
def create_scan(req: ScanRequest):
    target_url = None
    if "pentest" in req.scan_types:
        target = store.get_target(req.target_id) if req.target_id else None
        if not target or not target.get("verified"):
            raise HTTPException(400, "pentest needs a registered and verified target_id")
        target_url = target["base_url"]

    needs_upload = "sast" in req.scan_types
    job = store.new_job(project=req.project, branch=req.branch, scan_types=list(req.scan_types),
                        requester=req.requester, source="dashboard",
                        status="AWAITING_UPLOAD" if needs_upload else "QUEUED",
                        target_id=req.target_id, target_url=target_url)
    if not needs_upload:
        store.enqueue(job)
        return {"job_id": job["job_id"], "status": "QUEUED"}
    return {"job_id": job["job_id"], "status": "AWAITING_UPLOAD",
            "upload": store.presigned_upload(job["source_key"]),
            "next": f"POST /api/scans/{job['job_id']}/start after the upload finishes"}


@app.post("/api/scans/{job_id}/start", dependencies=[Depends(require_api_key)])
def start_scan(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    if job["status"] != "AWAITING_UPLOAD":
        raise HTTPException(409, f"job is {job['status']}")
    if not store.object_exists(job["source_key"]):
        raise HTTPException(400, "source.zip has not been uploaded yet")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "source.zip")
        store.download_to(job["source_key"], path)
        try:
            validate_zip(path)
        except UnsafeArchiveError as exc:
            store.set_job_status(job_id, "FAILED")
            raise HTTPException(400, f"rejected archive: {exc}")
    store.enqueue(job)
    return {"job_id": job_id, "status": "QUEUED"}


@app.get("/api/scans/{job_id}", dependencies=[Depends(require_api_key)])
def get_scan(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    links = {t: store.presigned_download(r["sarif_key"]) for t, r in job.get("results", {}).items()
             if r.get("sarif_key")}
    return {**job, "report_links": links}


@app.get("/api/scans", dependencies=[Depends(require_api_key)])
def list_scans(project: str, branch: str = "main"):
    return store.list_jobs(project, branch)


# ---------- findings ----------

@app.get("/api/findings", dependencies=[Depends(require_api_key)])
def list_findings(project: str, branch: str = "main", status: str | None = None):
    return store.list_findings(project, branch, status)


@app.post("/api/findings/suppress", dependencies=[Depends(require_api_key)])
def suppress(req: SuppressRequest):
    try:
        store.suppress_finding(req.project, req.branch, req.fingerprint, req.reason, req.requester)
    except Exception as exc:
        raise HTTPException(404, "finding not found") from exc
    return {"fingerprint": req.fingerprint, "status": "SUPPRESSED"}


# ---------- pentest targets ----------

@app.post("/api/targets", dependencies=[Depends(require_api_key)], status_code=201)
def register_target(req: TargetRequest):
    try:
        base = validate_target_url(req.base_url, allow_private=settings.allow_private_targets)
    except UnsafeTargetError as exc:
        raise HTTPException(400, str(exc))
    item = {"target_id": str(uuid.uuid4()), "base_url": base, "owner": req.owner,
            "token": new_verification_token(), "verified": False, "created_at": store.now()}
    store.put_target(item)
    return {"target_id": item["target_id"], "base_url": base,
            "instructions": f"Serve this exact text at {verification_url(base)}",
            "token": item["token"]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@app.post("/api/targets/{target_id}/verify", dependencies=[Depends(require_api_key)])
def verify_target(target_id: str):
    target = store.get_target(target_id)
    if not target:
        raise HTTPException(404, "target not found")
    try:
        validate_target_url(target["base_url"], allow_private=settings.allow_private_targets)
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(verification_url(target["base_url"]), timeout=5) as resp:
            body = resp.read(1024).decode(errors="replace").strip()
    except (UnsafeTargetError, urllib.error.URLError, TimeoutError) as exc:
        raise HTTPException(400, f"could not fetch verification file: {exc}")
    if body != target["token"]:
        raise HTTPException(400, "verification token does not match")
    store.mark_target_verified(target_id)
    return {"target_id": target_id, "verified": True}


# ---------- GitHub webhook ----------

def _fetch_and_enqueue(job: dict, repo: str, sha: str) -> None:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "source.zip")
            github.download_zipball(repo, sha, secret(settings.github_token_param), path,
                                    settings.max_upload_bytes)
            validate_zip(path)
            store.upload_file(path, job["source_key"])
        store.enqueue(job)
    except Exception:
        log.exception("could not fetch source for job %s", job["job_id"])
        store.set_job_status(job["job_id"], "FAILED")


@app.post("/webhooks/github")
async def github_webhook(request: Request, background: BackgroundTasks,
                         x_github_event: str | None = Header(default=None),
                         x_hub_signature_256: str | None = Header(default=None)):
    body = await request.body()
    if not verify_github_signature(secret(settings.webhook_secret_param), body, x_hub_signature_256):
        raise HTTPException(401, "bad signature")
    if x_github_event == "ping":
        return {"ok": True}
    if x_github_event != "pull_request":
        return {"ignored": x_github_event}

    payload = await request.json()
    if payload.get("action") not in PR_ACTIONS:
        return {"ignored": payload.get("action")}
    pr = payload["pull_request"]
    repo = payload["repository"]["full_name"]
    job = store.new_job(project=repo, branch=pr["head"]["ref"], base_branch=pr["base"]["ref"],
                        scan_types=["sast"], requester=pr["user"]["login"], source="github",
                        status="FETCHING_SOURCE", repo=repo, commit_sha=pr["head"]["sha"],
                        pr_number=pr["number"])
    # GitHub expects a reply within 10 s, so the zip download happens after we answer.
    background.add_task(_fetch_and_enqueue, job, repo, pr["head"]["sha"])
    return {"job_id": job["job_id"]}
