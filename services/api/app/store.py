"""Thin AWS data access layer. Keep boto3 calls here, not in routes."""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from ush_core.jobs import new_job_item, scan_message

from .config import settings

log = logging.getLogger("ush.api")

_ddb: Any = boto3.resource("dynamodb", region_name=settings.region)  # boto3 ships no types
_s3 = boto3.client("s3", region_name=settings.region)
_sqs = boto3.client("sqs", region_name=settings.region)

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
    return item


def get_job(job_id: str) -> dict | None:
    return jobs.get_item(Key={"job_id": job_id}).get("Item")


def list_jobs(project: str, branch: str, limit: int = 50) -> list[dict]:
    resp = jobs.query(IndexName="by_project_branch",
                      KeyConditionExpression=Key("project_branch").eq(f"{project}#{branch}"),
                      ScanIndexForward=False, Limit=limit)
    return resp["Items"]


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


def get_target(target_id: str) -> dict | None:
    return targets.get_item(Key={"target_id": target_id}).get("Item")


def mark_target_verified(target_id: str) -> None:
    targets.update_item(Key={"target_id": target_id}, UpdateExpression="SET verified = :v, verified_at = :t",
                        ExpressionAttributeValues={":v": True, ":t": now()})
