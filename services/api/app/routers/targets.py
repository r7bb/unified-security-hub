import logging
import urllib.error
import urllib.request
import uuid

from fastapi import APIRouter, Depends, HTTPException

from ush_core.targets import UnsafeTargetError, new_verification_token, validate_target_url, verification_url

from .. import store
from ..config import settings
from ..deps import require_api_key
from ..schemas import TargetRequest

log = logging.getLogger("ush.api")
router = APIRouter(dependencies=[Depends(require_api_key)])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@router.post("/api/targets", status_code=201)
def register_target(req: TargetRequest):
    try:
        base = validate_target_url(req.base_url, allow_private=settings.allow_private_targets,
                                   allowed_networks=settings.pentest_allowed_networks)
    except UnsafeTargetError as exc:
        raise HTTPException(400, str(exc)) from exc
    item = {
        "target_id": str(uuid.uuid4()),
        "base_url": base,
        "owner": req.owner,
        "token": new_verification_token(),
        "verified": False,
        "created_at": store.now(),
    }
    store.put_target(item)
    return {
        "target_id": item["target_id"],
        "base_url": base,
        "instructions": f"Serve this exact text at {verification_url(base)}",
        "token": item["token"],
    }


@router.get("/api/targets")
def list_targets():
    """Registered targets, newest first, without their verification tokens."""
    return store.list_targets()


@router.post("/api/targets/{target_id}/verify")
def verify_target(target_id: str):
    target = store.get_target(target_id)
    if not target:
        raise HTTPException(404, "target not found")
    try:
        validate_target_url(target["base_url"], allow_private=settings.allow_private_targets,
                                   allowed_networks=settings.pentest_allowed_networks)
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(verification_url(target["base_url"]), timeout=5) as resp:
            body = resp.read(1024).decode(errors="replace").strip()
    except UnsafeTargetError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        # The detail (refused, timed out, reset) would map which internal ports are open, so it stays in the log.
        log.info("verification fetch for target %s failed: %s", target_id, exc)
        raise HTTPException(400, "could not fetch the verification file") from exc
    if body != target["token"]:
        raise HTTPException(400, "verification token does not match")
    store.mark_target_verified(target_id)
    return {"target_id": target_id, "verified": True}
