"""Dispatcher Lambda: SQS scan job -> ECS RunTask, with a concurrency cap.

Message shape: docs/CONTRACTS.md (C2).

When the cap is reached the job is not failed. It is re-sent with a delay and a
deferral counter, so SQS receive attempts (and the dead letter queue after 3)
stay reserved for real errors such as RunTask API failures.

Each scan starts at most one task (docs/DECISIONS.md D17). A scan is claimed
QUEUED -> STARTING before RunTask, and RunTask gets a clientToken per scan, so a
duplicate delivery or a retry after a crash gets the same task back from ECS.
"""

import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

log = logging.getLogger()
log.setLevel(logging.INFO)

ecs = boto3.client("ecs")
sqs = boto3.client("sqs")
ddb = boto3.resource("dynamodb")

CLUSTER = os.environ["CLUSTER"]
QUEUE_URL = os.environ["QUEUE_URL"]
JOBS_TABLE = os.environ["JOBS_TABLE"]
BUCKET = os.environ["BUCKET"]
SUBNETS = os.environ["SUBNETS"].split(",")
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT_SCANS", "4"))
MAX_DEFERRALS = int(os.environ.get("MAX_DEFERRALS", "20"))
TASKS = {
    "sast": {"taskDefinition": os.environ["SAST_TASK_DEF"], "sg": os.environ["SAST_SG"], "container": "sast"},
    "pentest": {"taskDefinition": os.environ["PENTEST_TASK_DEF"], "sg": os.environ["PENTEST_SG"],
                "container": "pentest"},
}

jobs = ddb.Table(JOBS_TABLE)


def running_tasks() -> int:
    count = 0
    for page in ecs.get_paginator("list_tasks").paginate(cluster=CLUSTER, desiredStatus="RUNNING"):
        count += len(page["taskArns"])
    return count


def defer(msg: dict) -> None:
    n = msg.get("deferrals", 0) + 1
    if n > MAX_DEFERRALS:
        raise RuntimeError(f"job {msg['job_id']} deferred {n} times, giving up")
    msg["deferrals"] = n
    sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(msg), DelaySeconds=min(900, 30 * n))
    log.info("cap reached, deferred job %s (attempt %d)", msg["job_id"], n)


def launch(msg: dict, scan_type: str) -> str:
    cfg = TASKS[scan_type]
    env = [
        {"name": "JOB_ID", "value": msg["job_id"]},
        {"name": "SCAN_TYPE", "value": scan_type},
        {"name": "BUCKET", "value": BUCKET},
        {"name": "REPORT_KEY", "value": f"reports/{msg['job_id']}/{scan_type}.raw.json"},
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
        startedBy=f"ush-{msg['job_id']}"[:36],
        networkConfiguration={"awsvpcConfiguration": {
            "subnets": SUBNETS, "securityGroups": [cfg["sg"]], "assignPublicIp": "ENABLED"}},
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


def claim(job_id: str, scan_type: str) -> None:
    """QUEUED -> STARTING. Losing the race is fine: the winner's RunTask uses the same clientToken."""
    _conditional_update(
        Key={"job_id": job_id},
        UpdateExpression="SET scan_status.#t = :s",
        ConditionExpression="scan_status.#t = :q",
        ExpressionAttributeNames={"#t": scan_type},
        ExpressionAttributeValues={":s": "STARTING", ":q": "QUEUED"},
    )


def mark_running(job_id: str, scan_type: str, arn: str) -> None:
    """STARTING -> RUNNING with the task ARN. Skipped if a duplicate delivery or the processor got there first."""
    if not _conditional_update(
        Key={"job_id": job_id},
        UpdateExpression="SET scan_status.#t = :r, task_arns.#t = :a, #s = :r",
        ConditionExpression="scan_status.#t = :st",
        ExpressionAttributeNames={"#t": scan_type, "#s": "status"},
        ExpressionAttributeValues={":r": "RUNNING", ":a": arn, ":st": "STARTING"},
    ):
        log.info("job %s %s already moved past STARTING, leaving it", job_id, scan_type)


def dispatch(msg: dict) -> None:
    job = jobs.get_item(Key={"job_id": msg["job_id"]}).get("Item")
    if not job:
        raise RuntimeError(f"unknown job {msg['job_id']}")
    states = job.get("scan_status", {})
    # STARTING means an earlier delivery claimed the scan; RunTask with the same token returns its task.
    pending = [t for t in msg["scan_types"] if states.get(t) in ("QUEUED", "STARTING")]
    if not pending:
        log.info("job %s has nothing pending, skipping duplicate delivery", msg["job_id"])
        return
    new = [t for t in pending if states.get(t) == "QUEUED"]
    if new and running_tasks() + len(new) > MAX_CONCURRENT:
        defer(msg)
        return
    for scan_type in pending:
        if states.get(scan_type) == "QUEUED":
            claim(msg["job_id"], scan_type)
        arn = launch(msg, scan_type)
        mark_running(msg["job_id"], scan_type, arn)
        log.info("launched %s for job %s: %s", scan_type, msg["job_id"], arn)


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            dispatch(json.loads(record["body"]))
        except Exception:
            log.exception("dispatch failed for message %s", record.get("messageId"))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
