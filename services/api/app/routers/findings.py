from fastapi import APIRouter, Depends, HTTPException

from .. import store
from ..deps import require_api_key
from ..schemas import SuppressRequest

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/api/findings")
def list_findings(project: str, branch: str = "main", status: str | None = None):
    return store.list_findings(project, branch, status)


@router.post("/api/findings/suppress")
def suppress(req: SuppressRequest):
    try:
        store.suppress_finding(req.project, req.branch, req.fingerprint, req.reason, req.requester)
    except store.FindingNotFound as exc:
        raise HTTPException(404, "finding not found") from exc
    return {"fingerprint": req.fingerprint, "status": "SUPPRESSED"}
