"""Reaper Lambda: every scan ends COMPLETED or FAILED (docs/DECISIONS.md D16).

Two EventBridge triggers (infra/terraform/reaper.tf):
* ECS Task State Change, STOPPED, in our cluster. If the task left no report, it crashed, ran out of
  memory, never started, or exited without writing one.
* A schedule every 5 minutes. Scans past their time box (their task is stopped), scans stuck STARTING,
  and jobs stuck FETCHING_SOURCE.

The reaper never writes job state. It writes the missing report as an error envelope, only if no report
exists (S3 conditional write), and the processor fails the scan through its normal path: one writer for
scan outcomes, alerts and GitHub statuses.
"""

import json
import logging
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope
from ush_core.jobs import FETCHING_SOURCE, QUEUED, RUNNING, Timeouts, overdue, stop_reason

log = logging.getLogger()
log.setLevel(logging.INFO)

ecs = boto3.client("ecs")
s3 = boto3.client("s3")
jobs = boto3.resource("dynamodb").Table(os.environ["JOBS_TABLE"])

CLUSTER = os.environ["CLUSTER"]
BUCKET = os.environ["BUCKET"]
LIMITS = Timeouts(
    scan={"sast": int(os.environ.get("SAST_TIMEOUT_SECONDS", "600")),
          "pentest": int(os.environ.get("PENTEST_TIMEOUT_SECONDS", "1800"))},
    grace=int(os.environ.get("GRACE_SECONDS", "300")),
    start=int(os.environ.get("START_TIMEOUT_SECONDS", "600")),
    fetch=int(os.environ.get("FETCH_TIMEOUT_SECONDS", "900")),
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def report_key(job_id: str, scan_type: str) -> str:
    return f"reports/{job_id}/{scan_type}.raw.json"


def write_error_report(job_id: str, scan_type: str, error: str) -> bool:
    """Write an error envelope unless a report already exists. True if this call wrote it."""
    envelope = build_envelope(job_id, scan_type, [], started_at=now().isoformat(), error=error)
    try:
        s3.put_object(Bucket=BUCKET, Key=report_key(job_id, scan_type), Body=json.dumps(envelope).encode(),
                      ContentType="application/json", ServerSideEncryption="AES256", IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("PreconditionFailed", "ConditionalRequestConflict"):
            log.info("job %s %s already has a report, leaving it", job_id, scan_type)
            return False
        raise
    log.warning("job %s %s failed: %s", job_id, scan_type, error)
    return True


def on_task_stopped(detail: dict) -> None:
    env = {e["name"]: e["value"]
           for override in detail.get("overrides", {}).get("containerOverrides", [])
           for e in override.get("environment", [])}
    job_id, scan_type = env.get("JOB_ID"), env.get("SCAN_TYPE")
    if not job_id or not scan_type:
        log.info("task %s is not a scan, ignoring", detail.get("taskArn"))
        return
    write_error_report(job_id, scan_type, f"{stop_reason(detail)}; no report was written")


def unfinished_jobs() -> list[dict]:
    """At our scale a filtered scan every 5 minutes is cheaper and simpler than an index."""
    kwargs = {
        "FilterExpression": "#s IN (:f, :q, :r)",
        "ExpressionAttributeNames": {"#s": "status"},
        "ExpressionAttributeValues": {":f": FETCHING_SOURCE, ":q": QUEUED, ":r": RUNNING},
    }
    items = []
    while True:
        page = jobs.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def sweep() -> None:
    checked_at = now()
    for job in unfinished_jobs():
        for scan_type, reason, task_arn in overdue(job, checked_at, LIMITS):
            if task_arn:
                ecs.stop_task(cluster=CLUSTER, task=task_arn, reason=f"ush reaper: {reason}"[:255])
            write_error_report(job["job_id"], scan_type, reason)


def handler(event, context):
    kind = event.get("detail-type")
    if kind == "ECS Task State Change":
        on_task_stopped(event["detail"])
    elif kind == "Scheduled Event":
        sweep()
    else:
        log.warning("unexpected event %s", kind)
