"""Thin AWS data access layer. Keep boto3 calls here, not in routes."""

import json
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .config import settings

_ddb = boto3.resource("dynamodb", region_name=settings.region)
_s3 = boto3.client("s3", region_name=settings.region)
_sqs = boto3.client("sqs", region_name=settings.region)

jobs = _ddb.Table(settings.jobs_table)
targets = _ddb.Table(settings.targets_table)
findings = _ddb.Table(settings.findings_table)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_job(*, project: str, branch: str, scan_types: list[str], requester: str, source: str,
            status: str, **extra) -> dict:
    job_id = str(uuid.uuid4())
    item = {
        "job_id": job_id, "project": project, "branch": branch,
        "project_branch": f"{project}#{branch}", "scan_types": scan_types,
        "requester": requester, "source": source, "status": status,
        "scan_status": {t: "QUEUED" for t in scan_types},
        "task_arns": {}, "started_at": {}, "results": {}, "errors": {},
        "created_at": now(), "updated_at": now(),
        **{k: v for k, v in extra.items() if v is not None},
    }
    if "sast" in scan_types:
        item["source_key"] = f"uploads/{job_id}/source.zip"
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


def enqueue(job: dict) -> None:
    msg = {"job_id": job["job_id"], "scan_types": job["scan_types"]}
    if "sast" in job["scan_types"]:
        msg["source_key"] = job["source_key"]
    if "pentest" in job["scan_types"]:
        msg["target_url"] = job["target_url"]
    _sqs.send_message(QueueUrl=settings.queue_url, MessageBody=json.dumps(msg))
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


def download_to(key: str, path: str) -> None:
    _s3.download_file(settings.bucket, key, path)


def upload_file(path: str, key: str) -> None:
    _s3.upload_file(path, settings.bucket, key, ExtraArgs={"ServerSideEncryption": "AES256"})


def object_exists(key: str) -> bool:
    try:
        _s3.head_object(Bucket=settings.bucket, Key=key)
        return True
    except _s3.exceptions.ClientError:
        return False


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
