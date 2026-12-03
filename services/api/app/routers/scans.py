from fastapi import APIRouter, Depends, HTTPException

from .. import store
from ..deps import require_api_key
from ..schemas import ScanRequest

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/api/scans", status_code=201)
def create_scan(req: ScanRequest):
    target_url = None
    if "pentest" in req.scan_types:
        target = store.get_target(req.target_id) if req.target_id else None
        if not target or not target.get("verified"):
            raise HTTPException(400, "pentest needs a registered and verified target_id")
        target_url = target["base_url"]

    needs_upload = "sast" in req.scan_types
    job = store.new_job(
        project=req.project,
        branch=req.branch,
        scan_types=list(req.scan_types),
        requester=req.requester,
        source="dashboard",
        status="AWAITING_UPLOAD" if needs_upload else "QUEUED",
        target_id=req.target_id,
        target_url=target_url,
    )
    if not needs_upload:
        store.enqueue(job)
        return {"job_id": job["job_id"], "status": "QUEUED"}
    return {
        "job_id": job["job_id"],
        "status": "AWAITING_UPLOAD",
        "upload": store.presigned_upload(job["source_key"]),
        "next": f"POST /api/scans/{job['job_id']}/start after the upload finishes",
    }


@router.post("/api/scans/{job_id}/start")
def start_scan(job_id: str):
    """Queue an uploaded job at once. The SAST worker checks the archive and fails the job if it is unsafe (D27)."""
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    if job["status"] != "AWAITING_UPLOAD":
        raise HTTPException(409, f"job is {job['status']}")
    try:
        store.source_uploaded(job["source_key"])
    except store.SourceMissing as exc:
        raise HTTPException(400, "source.zip has not been uploaded yet") from exc
    try:
        store.start_job(job)
    except store.JobNotAwaiting as exc:
        raise HTTPException(409, "job was already started") from exc
    return {"job_id": job_id, "status": "QUEUED"}


@router.get("/api/scans/{job_id}")
def get_scan(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    links = {
        t: store.presigned_download(r["sarif_key"])
        for t, r in job.get("results", {}).items()
        if r.get("sarif_key")
    }
    return {**job, "report_links": links}


@router.get("/api/scans")
def list_scans(project: str, branch: str = "main"):
    return store.list_jobs(project, branch)
