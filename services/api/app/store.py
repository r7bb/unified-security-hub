"""Thin AWS data access layer. Keep boto3 calls here, not in routes."""

import json
import logging
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

from ush_core.jobs import new_job_item, scan_message

from .config import settings

log = logging.getLogger("ush.api")

# boto3 pools 10 connections per client. A burst of 20 starts makes about 20 concurrent calls to each of S3, DynamoDB
# and SQS from one process, so with the default half of them waited for a connection (A8).
AWS_MAX_POOL_CONNECTIONS = 50
_aws_config = Config(max_pool_connections=AWS_MAX_POOL_CONNECTIONS)

_ddb: Any = boto3.resource("dynamodb", region_name=settings.region, config=_aws_config)  # boto3 ships no types
_s3 = boto3.client("s3", region_name=settings.region, config=_aws_config)
_sqs = boto3.client("sqs", region_name=settings.region, config=_aws_config)

jobs = _ddb.Table(settings.jobs_table)
targets = _ddb.Table(settings.targets_table)
findings = _ddb.Table(settings.findings_table)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_job(*, project: str, branch: str, scan_types: list[str], requester: str, source: str,
            status: str, **extra) -> dict:
    item = new_job_item(job_id=str(uuid.uuid4()), project=project, branch=branch, scan_types=scan_types,
                        requester=requester, source=source, status=status, created_at=now(), **extra)
    jobs.put_item(Item=item)
    _forget("projects")
    return item


def get_job(job_id: str) -> dict | None:
    return jobs.get_item(Key={"job_id": job_id}).get("Item")


def list_jobs(project: str, branch: str, limit: int = 50) -> list[dict]:
    resp = jobs.query(IndexName="by_project_branch",
                      KeyConditionExpression=Key("project_branch").eq(f"{project}#{branch}"),
                      ScanIndexForward=False, Limit=limit)
    return resp["Items"]


# Listings scan a whole table, so they read at most MAX_LIST_PAGES pages of LIST_PAGE_SIZE items (10,000 items).
LIST_PAGE_SIZE = 500
MAX_LIST_PAGES = 20


def _scan(table: Any, fields: list[str]) -> list[dict]:
    """Read only these fields from every item, up to the page bound. Logs when the bound cuts the listing short."""
    names = {f"#f{i}": field for i, field in enumerate(fields)}
    kwargs: dict[str, Any] = {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names,
                              "Limit": LIST_PAGE_SIZE}
    items: list[dict] = []
    for _ in range(MAX_LIST_PAGES):
        page = table.scan(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        kwargs = {**kwargs, "ExclusiveStartKey": page["LastEvaluatedKey"]}
    log.warning("listing %s stopped after %d pages (%d items)", table.name, MAX_LIST_PAGES, len(items))
    return items


# The console asks for these on every page load. A short cache keeps that from scanning a table each time (T5);
# the API's own writes clear it, so a target or project it just created shows at once.
LIST_CACHE_SECONDS = 15
_list_cache: dict[str, tuple[float, list[dict]]] = {}


def _cached(name: str, load: Callable[[], list[dict]]) -> list[dict]:
    hit = _list_cache.get(name)
    if hit and time.monotonic() - hit[0] < LIST_CACHE_SECONDS:
        return hit[1]
    value = load()
    _list_cache[name] = (time.monotonic(), value)
    return value


def _forget(name: str) -> None:
    _list_cache.pop(name, None)


def _load_projects() -> list[dict]:
    branches: dict[str, set[str]] = {}
    for item in _scan(jobs, ["project", "branch"]):
        if "project" in item and "branch" in item:  # every job has both; skip a hand-written item without them
            branches.setdefault(item["project"], set()).add(item["branch"])
    return [{"project": p, "branches": sorted(b)} for p, b in sorted(branches.items())]


def list_projects() -> list[dict]:
    """Each project that has a job, with the branches it was scanned on, both sorted."""
    return _cached("projects", _load_projects)


# The token is the ownership proof, so a listing never reads it (threat model: target ownership).
TARGET_LIST_FIELDS = ["target_id", "base_url", "owner", "verified", "created_at", "verified_at"]


def list_targets() -> list[dict]:
    """Registered targets without their tokens, newest first."""
    return _cached("targets", lambda: sorted(_scan(targets, TARGET_LIST_FIELDS),
                                             key=lambda t: t.get("created_at", ""), reverse=True))


def set_job_status(job_id: str, status: str) -> None:
    jobs.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :s, updated_at = :u",
                     ExpressionAttributeNames={"#s": "status"},
                     ExpressionAttributeValues={":s": status, ":u": now()})


class JobNotAwaiting(Exception):
    """The job is no longer waiting for its upload: another start claimed it first."""


def _move_status(job_id: str, before: str, after: str) -> None:
    """Change the job's status only if it is still `before`. Raises JobNotAwaiting otherwise."""
    try:
        jobs.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :a, updated_at = :u",
                         ConditionExpression="#s = :b", ExpressionAttributeNames={"#s": "status"},
                         ExpressionAttributeValues={":a": after, ":b": before, ":u": now()})
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise JobNotAwaiting(job_id) from exc
        raise


def claim_start(job_id: str) -> None:
    _move_status(job_id, "AWAITING_UPLOAD", "QUEUED")


def start_job(job: dict) -> None:
    """Claim the job, then send its scan message, so two concurrent starts queue it once."""
    claim_start(job["job_id"])
    try:
        _sqs.send_message(QueueUrl=settings.queue_url, MessageBody=json.dumps(scan_message(job)))
    except Exception:
        try:
            _move_status(job["job_id"], "QUEUED", "AWAITING_UPLOAD")  # give it back so the start can be retried
        except Exception as give_back_error:
            # The reaper ends a scan left QUEUED past the queue limit (A7); the send error is what the caller needs.
            log.warning("job %s could not be given back after a failed send: %s", job["job_id"],
                        type(give_back_error).__name__)
        raise


def enqueue(job: dict) -> None:
    _sqs.send_message(QueueUrl=settings.queue_url, MessageBody=json.dumps(scan_message(job)))
    set_job_status(job["job_id"], "QUEUED")


def presigned_upload(key: str) -> dict:
    return _s3.generate_presigned_post(
        Bucket=settings.bucket, Key=key,
        Fields={"x-amz-server-side-encryption": "AES256", "Content-Type": "application/zip"},
        Conditions=[["content-length-range", 1, settings.max_upload_bytes],
                    {"x-amz-server-side-encryption": "AES256"}, {"Content-Type": "application/zip"}],
        ExpiresIn=settings.link_ttl_seconds,
    )


def presigned_download(key: str) -> str:
    return _s3.generate_presigned_url("get_object", Params={"Bucket": settings.bucket, "Key": key},
                                      ExpiresIn=settings.link_ttl_seconds)


class SourceMissing(Exception):
    """No object at this key: the upload never happened or has expired."""


def source_uploaded(key: str) -> None:
    """Raise SourceMissing unless an object exists at key. A HEAD request, so start never downloads the zip (D27).

    S3 answers a HEAD for a missing key with 404 only when the caller may list the bucket (LabRole may); otherwise
    with 403, which surfaces as a server error rather than as "not uploaded".
    """
    try:
        _s3.head_object(Bucket=settings.bucket, Key=key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            raise SourceMissing(key) from exc
        raise


def upload_file(path: str, key: str) -> None:
    _s3.upload_file(path, settings.bucket, key, ExtraArgs={"ServerSideEncryption": "AES256"})


def list_findings(project: str, branch: str, status: str | None = None) -> list[dict]:
    items, kwargs = [], {"KeyConditionExpression": Key("project_branch").eq(f"{project}#{branch}")}
    while True:
        page = findings.query(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return [i for i in items if status is None or i.get("status") == status]


class FindingNotFound(Exception):
    """No finding with this fingerprint on the project and branch."""


def suppress_finding(project: str, branch: str, fp: str, reason: str, requester: str) -> None:
    try:
        findings.update_item(
            Key={"project_branch": f"{project}#{branch}", "fingerprint": fp},
            UpdateExpression="SET #s = :s, suppressed_reason = :r, suppressed_by = :b, suppressed_at = :t",
            ConditionExpression="attribute_exists(fingerprint)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": "SUPPRESSED", ":r": reason, ":b": requester, ":t": now()},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise FindingNotFound(fp) from exc
        raise


def put_target(item: dict) -> None:
    targets.put_item(Item=item)
    _forget("targets")


def get_target(target_id: str) -> dict | None:
    return targets.get_item(Key={"target_id": target_id}).get("Item")


def mark_target_verified(target_id: str) -> None:
    targets.update_item(Key={"target_id": target_id}, UpdateExpression="SET verified = :v, verified_at = :t",
                        ExpressionAttributeValues={":v": True, ":t": now()})
    _forget("targets")
