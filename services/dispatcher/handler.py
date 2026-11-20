"""Dispatcher Lambda: SQS scan job -> ECS RunTask, with a concurrency cap.

Message shape: docs/CONTRACTS.md (C2).

When the cap is reached the job is not failed. It is re-sent after a short fixed
delay with a little jitter, so a slot that frees up is used within about 45 s, and
SQS receive attempts (and the dead letter queue after 3) stay reserved for real
errors such as RunTask API failures. A scan whose job was queued more than
MAX_QUEUE_SECONDS ago is never claimed; the message goes to the dead letter queue
and the reaper, which waits longer on the same clock, fails the scan (D16).

Each scan starts at most one task (docs/DECISIONS.md D17). A scan is claimed
QUEUED -> STARTING before RunTask, and RunTask gets a clientToken per scan, so a
duplicate delivery or a retry after a crash gets the same task back from ECS.
"""

import json
import logging
import os
import random
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

log = logging.getLogger()
log.setLevel(logging.INFO)

ecs = boto3.client("ecs")
sqs = boto3.client("sqs")
ddb: Any = boto3.resource("dynamodb")  # boto3 ships no types

CLUSTER = os.environ["CLUSTER"]
QUEUE_URL = os.environ["QUEUE_URL"]
JOBS_TABLE = os.environ["JOBS_TABLE"]
BUCKET = os.environ["BUCKET"]
SUBNETS = os.environ["SUBNETS"].split(",")
# DISABLED in the private subnets, where workers reach AWS through VPC endpoints (docs/DECISIONS.md D15).
ASSIGN_PUBLIC_IP = os.environ.get("ASSIGN_PUBLIC_IP", "ENABLED")
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT_SCANS", "4"))
DEFER_SECONDS = int(os.environ.get("DEFER_SECONDS", "30"))
DEFER_JITTER = int(os.environ.get("DEFER_JITTER_SECONDS", "15"))  # spreads a burst of waiting scans
# Measured from the job's updated_at, the reaper's clock too. Keep it well under the reaper's queue limit (4500 s),
# so a scan the reaper may fail is never launched.
MAX_QUEUE_SECONDS = int(os.environ.get("MAX_QUEUE_SECONDS", "3600"))
# Longer than the Lambda timeout and shorter than the SQS visibility timeout (infra/terraform).
RETRY_STARTING_AFTER = int(os.environ.get("RETRY_STARTING_AFTER", "120"))
TIMEOUTS = {"sast": os.environ.get("SAST_TIMEOUT_SECONDS", "600"),
            "pentest": os.environ.get("PENTEST_TIMEOUT_SECONDS", "1800")}
TASKS = {
    "sast": {"taskDefinition": os.environ["SAST_TASK_DEF"], "sg": os.environ["SAST_SG"], "container": "sast"},
    "pentest": {"taskDefinition": os.environ["PENTEST_TASK_DEF"], "sg": os.environ["PENTEST_SG"],
                "container": "pentest"},
}

jobs = ddb.Table(JOBS_TABLE)


def now() -> datetime:
    return datetime.now(timezone.utc)


def running_tasks() -> int:
    count = 0
    for page in ecs.get_paginator("list_tasks").paginate(cluster=CLUSTER, desiredStatus="RUNNING"):
        count += len(page["taskArns"])
    return count


def queued_for(job: dict) -> float:
    """Seconds since the job was queued. updated_at is set then; later writes only move it later."""
    since = job.get("updated_at") or job.get("created_at")
    return (now() - datetime.fromisoformat(since)).total_seconds() if since else 0.0


def defer(msg: dict) -> None:
    n = msg.get("deferrals", 0) + 1
    delay = DEFER_SECONDS + random.randint(0, DEFER_JITTER)
    sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps({**msg, "deferrals": n}), DelaySeconds=delay)
    log.info("cap reached, deferred job %s for %d s (attempt %d)", msg["job_id"], delay, n)


def launch(msg: dict, scan_type: str) -> str:
    cfg = TASKS[scan_type]
    env = [
        {"name": "JOB_ID", "value": msg["job_id"]},
        {"name": "SCAN_TYPE", "value": scan_type},
        {"name": "BUCKET", "value": BUCKET},
        {"name": "REPORT_KEY", "value": f"reports/{msg['job_id']}/{scan_type}.raw.json"},
        {"name": "SCAN_TIMEOUT_SECONDS", "value": TIMEOUTS[scan_type]},  # the worker's own time box (D16)
    ]
    if scan_type == "sast":
        env.append({"name": "SOURCE_KEY", "value": msg["source_key"]})
    else:
        env.append({"name": "TARGET_URL", "value": msg["target_url"]})

    resp = ecs.run_task(
        cluster=CLUSTER,
        launchType="FARGATE",
        taskDefinition=cfg["taskDefinition"],
        count=1,
        clientToken=f"{msg['job_id']}:{scan_type}",
        # startedBy is cut at 36 characters; tags carry the full job ID for tracing (docs/DECISIONS.md D21).
        tags=[{"key": "job_id", "value": msg["job_id"]}, {"key": "scan_type", "value": scan_type}],
        startedBy=f"ush-{msg['job_id']}"[:36],
        networkConfiguration={"awsvpcConfiguration": {
            "subnets": SUBNETS, "securityGroups": [cfg["sg"]], "assignPublicIp": ASSIGN_PUBLIC_IP}},
        overrides={"containerOverrides": [{"name": cfg["container"], "environment": env}]},
    )
    if resp.get("failures") or not resp.get("tasks"):
        raise RuntimeError(f"RunTask failed for {scan_type}: {resp.get('failures')}")
    return resp["tasks"][0]["taskArn"]


def _conditional_update(**kwargs) -> bool:
    """Run a conditional update. False means another writer moved the scan first."""
    try:
        jobs.update_item(**kwargs)
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def claim(job_id: str, scan_type: str) -> bool:
    """QUEUED -> STARTING. Only the delivery that wins goes on to RunTask."""
    return _conditional_update(
        Key={"job_id": job_id},
        UpdateExpression="SET scan_status.#t = :s, started_at.#t = :now",
        ConditionExpression="scan_status.#t = :q",
        ExpressionAttributeNames={"#t": scan_type},
        ExpressionAttributeValues={":s": "STARTING", ":q": "QUEUED", ":now": now().isoformat()},
    )


def mark_running(job_id: str, scan_type: str, arn: str) -> None:
    """STARTING -> RUNNING with the task ARN, unless the processor or the reaper already finished the scan."""
    if _conditional_update(
        Key={"job_id": job_id},
        UpdateExpression="SET scan_status.#t = :r, task_arns.#t = :a, #s = :r",
        ConditionExpression="scan_status.#t = :st",
        ExpressionAttributeNames={"#t": scan_type, "#s": "status"},
        ExpressionAttributeValues={":r": "RUNNING", ":a": arn, ":st": "STARTING"},
    ):
        return
    job = jobs.get_item(Key={"job_id": job_id}).get("Item", {})
    state, saved_arn = job.get("scan_status", {}).get(scan_type), job.get("task_arns", {}).get(scan_type)
    if state in ("RUNNING", "COMPLETED", "FAILED") and saved_arn in (None, arn):
        log.info("job %s %s is already %s, leaving it", job_id, scan_type, state)
    else:
        log.warning("job %s %s is %s with task %s, but RunTask returned %s", job_id, scan_type, state, saved_arn, arn)


def stale(job: dict, scan_type: str) -> bool:
    """A STARTING scan older than any dispatcher run: its claimer died between the claim and saving the task."""
    started = job.get("started_at", {}).get(scan_type)
    return not started or (now() - datetime.fromisoformat(started)).total_seconds() > RETRY_STARTING_AFTER


def start(msg: dict, scan_type: str) -> None:
    arn = launch(msg, scan_type)
    mark_running(msg["job_id"], scan_type, arn)
    log.info("launched %s for job %s: %s", scan_type, msg["job_id"], arn)


def dispatch(msg: dict) -> None:
    job = jobs.get_item(Key={"job_id": msg["job_id"]}).get("Item")
    if not job:
        raise RuntimeError(f"unknown job {msg['job_id']}")
    states = job.get("scan_status", {})
    new = [t for t in msg["scan_types"] if states.get(t) == "QUEUED"]
    # A fresh STARTING scan belongs to an invocation that is still running; leave it alone.
    retries = [t for t in msg["scan_types"] if states.get(t) == "STARTING" and stale(job, t)]
    if not new and not retries:
        log.info("job %s has nothing pending, skipping duplicate delivery", msg["job_id"])
        return
    # Retries reuse the same clientToken, so ECS returns the task the dead invocation started.
    for scan_type in retries:
        start(msg, scan_type)
    waited = queued_for(job)
    if new and waited > MAX_QUEUE_SECONDS:
        raise RuntimeError(f"job {msg['job_id']} waited {waited:.0f} s for a free slot, giving up; the reaper fails it")
    if new and running_tasks() + len(new) > MAX_CONCURRENT:
        defer(msg)
        return
    for scan_type in new:
        if claim(msg["job_id"], scan_type):
            start(msg, scan_type)
        else:
            log.info("job %s %s was claimed by another delivery", msg["job_id"], scan_type)


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            dispatch(json.loads(record["body"]))
        except Exception:
            log.exception("dispatch failed for message %s", record.get("messageId"))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
