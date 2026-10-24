import logging
import os
import tempfile

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from ush_core.safe_zip import validate_zip
from ush_core.webhook import verify_github_signature

from .. import github, store
from ..config import secret, settings

log = logging.getLogger("ush.api")
router = APIRouter()
PR_ACTIONS = {"opened", "synchronize", "reopened"}


def _fetch_and_enqueue(job: dict, repo: str, sha: str) -> None:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "source.zip")
            github.download_zipball(repo, sha, secret(settings.github_token_param), path, settings.max_upload_bytes)
            validate_zip(path)
            store.upload_file(path, job["source_key"])
        store.enqueue(job)
    except Exception:
        log.exception("could not fetch source for job %s", job["job_id"])
        store.set_job_status(job["job_id"], "FAILED")


@router.post("/webhooks/github")
async def github_webhook(
    request: Request,
    background: BackgroundTasks,
    x_github_event: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
):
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
    job = store.new_job(
        project=repo,
        branch=pr["head"]["ref"],
        base_branch=pr["base"]["ref"],
        scan_types=["sast"],
        requester=pr["user"]["login"],
        source="github",
        status="FETCHING_SOURCE",
        repo=repo,
        commit_sha=pr["head"]["sha"],
        pr_number=pr["number"],
    )
    # GitHub expects a reply within 10 s, so the zip download happens after we answer.
    background.add_task(_fetch_and_enqueue, job, repo, pr["head"]["sha"])
    return {"job_id": job["job_id"]}
