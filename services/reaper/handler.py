"""Reaper Lambda: every scan ends COMPLETED or FAILED (docs/DECISIONS.md D16).

Two EventBridge triggers (infra/terraform/reaper.tf):
* ECS Task State Change, STOPPED, in our cluster. If the task left no report, it crashed, ran out of
  memory, never started, or exited without writing one.
* A schedule every 5 minutes. Scans past their time box (their task is stopped), scans stuck STARTING,
  jobs stuck FETCHING_SOURCE, and scans left QUEUED past the queue limit (their message died in the
  dead letter queue, or the dispatcher gave up waiting for a slot).

The reaper never writes job state. It writes the missing report as an error envelope, only if no report
exists (S3 conditional write), and the processor fails the scan through its normal path: one writer for
scan outcomes, alerts and GitHub statuses.
"""

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope
from ush_core.jobs import FETCHING_SOURCE, QUEUED, RUNNING, Timeouts, overdue, stop_reason

log = logging.getLogger()
log.setLevel(logging.INFO)

ecs = boto3.client("ecs")
s3 = boto3.client("s3")
ddb: Any = boto3.resource("dynamodb")  # boto3 ships no types
jobs = ddb.Table(os.environ["JOBS_TABLE"])

CLUSTER = os.environ["CLUSTER"]
BUCKET = os.environ["BUCKET"]
SCAN_TYPES = frozenset({"sast", "pentest"})
JOB_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
WRITE_ATTEMPTS = 3
LIMITS = Timeouts(
    scan={"sast": int(os.environ.get("SAST_TIMEOUT_SECONDS", "600")),
          "pentest": int(os.environ.get("PENTEST_TIMEOUT_SECONDS", "1800"))},
    grace=int(os.environ.get("GRACE_SECONDS", "300")),
    start=int(os.environ.get("START_TIMEOUT_SECONDS", "600")),
    fetch=int(os.environ.get("FETCH_TIMEOUT_SECONDS", "900")),
    # The dispatcher gives up after an hour; the margin covers the dead letter queue's three receives.
    queue=int(os.environ.get("QUEUE_TIMEOUT_SECONDS", "4500")),
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def report_key(job_id: str, scan_type: str) -> str:
    return f"reports/{job_id}/{scan_type}.raw.json"


def write_error_report(job_id: str, scan_type: str, error: str) -> bool:
    """Write an error envelope unless a report already exists. True if this call wrote it."""
    if scan_type not in SCAN_TYPES or not JOB_ID.match(job_id):
        log.warning("refusing to write a report for job %r scan %r", job_id, scan_type)
        return False
    envelope = build_envelope(job_id, scan_type, [], started_at=now().isoformat(), error=error)
    for _ in range(WRITE_ATTEMPTS):
        try:
            s3.put_object(Bucket=BUCKET, Key=report_key(job_id, scan_type), Body=json.dumps(envelope).encode(),
                          ContentType="application/json", ServerSideEncryption="AES256", IfNoneMatch="*")
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "PreconditionFailed":
                log.info("job %s %s already has a report, leaving it", job_id, scan_type)
                return False
            if code == "ConditionalRequestConflict":  # a concurrent write on the key; S3 says retry
                continue
            raise
        log.warning("job %s %s failed: %s", job_id, scan_type, error)
        return True
    log.warning("job %s %s: report write kept conflicting, the next sweep retries", job_id, scan_type)
    return False


def job_for_task(task_arn: str) -> tuple[str, str] | None:
    """Fallback when a STOPPED event carries no environment: find the scan by its saved task ARN."""
    for job in unfinished_jobs():
        for scan_type, arn in job.get("task_arns", {}).items():
            if arn == task_arn:
                return job["job_id"], scan_type
    return None


def on_task_stopped(detail: dict) -> None:
    env = {e["name"]: e["value"]
           for override in detail.get("overrides", {}).get("containerOverrides", [])
           for e in override.get("environment", [])}
    job_id, scan_type = env.get("JOB_ID"), env.get("SCAN_TYPE")
    if not job_id or not scan_type:
        found = job_for_task(detail.get("taskArn", ""))
        if not found:
            log.warning("stopped task %s has no JOB_ID and matches no scan", detail.get("taskArn"))
            return
        job_id, scan_type = found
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


def reap(job: dict, checked_at: datetime) -> None:
    for scan_type, reason, task_arn in overdue(job, checked_at, LIMITS):
        # Report first, so the STOPPED event that StopTask causes finds it and keeps this clearer reason.
        if not write_error_report(job["job_id"], scan_type, reason) and job["scan_status"][scan_type] == RUNNING:
            log.warning("job %s %s is overdue but already has a report the processor has not finished",
                        job["job_id"], scan_type)
        if task_arn:
            try:
                ecs.stop_task(cluster=CLUSTER, task=task_arn, reason=f"ush reaper: {reason}"[:255])
            except Exception:
                log.exception("could not stop task %s", task_arn)


def sweep() -> None:
    checked_at = now()
    for job in unfinished_jobs():
        try:
            reap(job, checked_at)
        except Exception:
            # One bad item must not starve every job behind it on every run.
            log.exception("sweep skipped job %s", job.get("job_id"))


def handler(event, context):
    kind = event.get("detail-type")
    if kind == "ECS Task State Change":
        on_task_stopped(event["detail"])
    elif kind == "Scheduled Event":
        sweep()
    else:
        log.warning("unexpected event %s", kind)
