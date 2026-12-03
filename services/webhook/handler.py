"""Webhook Lambda: GitHub pull request events, behind the ALB at /webhooks/* (docs/DECISIONS.md D18).

PR gating works even when the API service is down. Two kinds of invocation:
* An ALB request. Verify the HMAC on the raw body, create the job (FETCHING_SOURCE), invoke this function
  again asynchronously to fetch the source, and answer 202. GitHub wants a reply within 10 s.
* {"fetch": {"job_id": ...}} from that async call. Download the PR commit zip under a size limit, check it,
  upload it, queue the scan. On failure, write an error report so the processor fails the scan and the PR
  gets a failing status (the same path the reaper uses).
"""

import base64
import json
import logging
import os
import re
import tempfile
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from http import HTTPStatus
from typing import Any

import boto3
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope
from ush_core.jobs import FETCHING_SOURCE, QUEUED, new_job_item, scan_message
from ush_core.safe_zip import UnsafeArchiveError, validate_zip
from ush_core.webhook import verify_github_signature

log = logging.getLogger()
log.setLevel(logging.INFO)

s3 = boto3.client("s3")
sqs = boto3.client("sqs")
ssm = boto3.client("ssm")
lambda_client = boto3.client("lambda")
ddb: Any = boto3.resource("dynamodb")  # boto3 ships no types
jobs = ddb.Table(os.environ["JOBS_TABLE"])

BUCKET = os.environ["BUCKET"]
QUEUE_URL = os.environ["QUEUE_URL"]
WEBHOOK_SECRET_PARAM = os.environ["WEBHOOK_SECRET_PARAM"]
GITHUB_TOKEN_PARAM = os.environ["GITHUB_TOKEN_PARAM"]
MAX_SOURCE_BYTES = int(os.environ.get("MAX_SOURCE_BYTES", str(50 * 1024 * 1024)))
SELF = os.environ["AWS_LAMBDA_FUNCTION_NAME"]
PR_ACTIONS = {"opened", "synchronize", "reopened"}
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SHA = re.compile(r"^[0-9a-f]{40}$")
# GitHub delivery IDs become job IDs, so a replayed or redelivered webhook maps to the job it already made.
DELIVERY_NAMESPACE = uuid.UUID("6b1b5b0e-3a7c-4f53-9a8e-4c0d2f6e1a90")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@lru_cache(maxsize=4)
def secret(name: str) -> str:
    return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def respond(status: int, body: dict) -> dict:
    """ALB Lambda target response. The description must be "200 OK" form; a bare "200" makes the ALB answer 502."""
    return {"statusCode": status, "statusDescription": f"{status} {HTTPStatus(status).phrase}", "isBase64Encoded": False,
            "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def raw_body(event: dict) -> bytes:
    body = event.get("body") or ""
    return base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()


def on_request(event: dict) -> dict:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    body = raw_body(event)
    if not verify_github_signature(secret(WEBHOOK_SECRET_PARAM), body, headers.get("x-hub-signature-256")):
        return respond(401, {"error": "bad signature"})
    gh_event = headers.get("x-github-event")
    if gh_event == "ping":
        return respond(200, {"ok": True})
    if gh_event != "pull_request":
        return respond(200, {"ignored": gh_event})

    try:
        payload = json.loads(body)
        action = payload.get("action")
        if action not in PR_ACTIONS:
            return respond(200, {"ignored": action})
        pr, repo = payload["pull_request"], payload["repository"]["full_name"]
        sha, branch, base, login, number = (pr["head"]["sha"], pr["head"]["ref"], pr["base"]["ref"],
                                            pr["user"]["login"], int(pr["number"]))
    except (ValueError, KeyError, TypeError, AttributeError):
        return respond(400, {"error": "not a pull request payload"})
    if not isinstance(login, str) or not login.strip():
        return respond(400, {"error": "pull request has no author"})  # every job names who asked (T3)
    if not REPO.match(repo) or not SHA.match(sha):
        return respond(400, {"error": "unexpected repository or commit"})

    delivery = headers.get("x-github-delivery")
    job_id = str(uuid.uuid5(DELIVERY_NAMESPACE, delivery)) if delivery else str(uuid.uuid4())
    job = new_job_item(
        job_id=job_id, project=repo, branch=branch, base_branch=base, scan_types=["sast"], requester=login,
        source="github", status=FETCHING_SOURCE, created_at=now(), repo=repo, commit_sha=sha, pr_number=number,
    )
    try:
        jobs.put_item(Item=job, ConditionExpression="attribute_not_exists(job_id)")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        log.info("delivery %s already created job %s", delivery, job_id)
        return respond(200, {"job_id": job_id, "duplicate": True})
    lambda_client.invoke(FunctionName=SELF, InvocationType="Event",
                         Payload=json.dumps({"fetch": {"job_id": job["job_id"]}}).encode())
    return respond(202, {"job_id": job["job_id"]})


def download_zipball(repo: str, sha: str, token: str, dest: str, max_bytes: int) -> None:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/zipball/{sha}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "unified-security-hub"},
    )
    written = 0
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while chunk := resp.read(64 * 1024):
            written += len(chunk)
            if written > max_bytes:
                raise UnsafeArchiveError("repository archive is larger than the upload limit")
            out.write(chunk)


def write_error_report(job: dict, error: str) -> None:
    envelope = build_envelope(job["job_id"], "sast", [], started_at=now(), error=error)
    try:
        s3.put_object(Bucket=BUCKET, Key=f"reports/{job['job_id']}/sast.raw.json", IfNoneMatch="*",
                      Body=json.dumps(envelope).encode(), ContentType="application/json",
                      ServerSideEncryption="AES256")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise


def fetch_failure(exc: Exception) -> str:
    """A fixed reason for the job: archive member names and messages come from the PR author."""
    if isinstance(exc, UnsafeArchiveError):
        return "could not fetch source: archive rejected"
    if isinstance(exc, urllib.error.HTTPError):
        return f"could not fetch source: GitHub answered HTTP {exc.code}"
    return "could not fetch source: download failed"


def fetch(job_id: str) -> None:
    job = jobs.get_item(Key={"job_id": job_id}).get("Item")
    if not job or job["status"] != FETCHING_SOURCE:
        # A duplicate async delivery, or a job the reaper already failed.
        log.info("job %s is not waiting for its source, skipping the fetch", job_id)
        return
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "source.zip")
            download_zipball(job["repo"], job["commit_sha"], secret(GITHUB_TOKEN_PARAM), path, MAX_SOURCE_BYTES)
            validate_zip(path)
            s3.upload_file(path, BUCKET, job["source_key"], ExtraArgs={"ServerSideEncryption": "AES256"})
    except Exception as exc:
        log.exception("could not fetch source for job %s", job_id)  # full detail stays in CloudWatch
        write_error_report(job, fetch_failure(exc))
        return
    sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(scan_message(job)))
    try:
        # Only from FETCHING_SOURCE: never revive a job the reaper already failed.
        jobs.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :q, updated_at = :u",
                         ConditionExpression="#s = :f", ExpressionAttributeNames={"#s": "status"},
                         ExpressionAttributeValues={":q": QUEUED, ":f": FETCHING_SOURCE, ":u": now()})
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def handler(event, context):
    if "requestContext" in event:  # an ALB request can never take the fetch path
        return on_request(event)
    if "fetch" in event:
        fetch(event["fetch"]["job_id"])
    return None
