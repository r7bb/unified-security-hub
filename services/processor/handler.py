"""Processor Lambda: S3 raw report -> SARIF, fingerprints, lifecycle, gate, alerts.

Triggered by s3:ObjectCreated on reports/{job_id}/{scan_type}.raw.json.
Contracts: docs/CONTRACTS.md (C3 raw envelope, C4 tables).
"""

import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from ush_core.fingerprint import fingerprint
from ush_core.jobs import COMPLETED, FAILED, TERMINAL, job_outcome
from ush_core.lifecycle import Status, diff, evaluate_gate
from ush_core.normalize import parse_envelope, to_sarif

import github_client

log = logging.getLogger()
log.setLevel(logging.INFO)

s3 = boto3.client("s3")
sns = boto3.client("sns")
ssm = boto3.client("ssm")
ddb: Any = boto3.resource("dynamodb")  # boto3 ships no types

jobs = ddb.Table(os.environ["JOBS_TABLE"])
findings_table = ddb.Table(os.environ["FINDINGS_TABLE"])
TOPIC_ARN = os.environ["ALERT_TOPIC_ARN"]
GITHUB_TOKEN_PARAM = os.environ.get("GITHUB_TOKEN_PARAM", "")
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "")

_token_cache: dict[str, str] = {}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def github_token() -> str:
    if "t" not in _token_cache:
        _token_cache["t"] = ssm.get_parameter(Name=GITHUB_TOKEN_PARAM, WithDecryption=True)["Parameter"]["Value"]
    return _token_cache["t"]


def load_state(project_branch: str, scan_type: str) -> dict[str, dict]:
    items, kwargs = [], {"KeyConditionExpression": Key("project_branch").eq(project_branch)}
    while True:
        page = findings_table.query(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return {i["fingerprint"]: i for i in items if i.get("scan_type") == scan_type}


def baseline(job: dict, scan_type: str) -> dict[str, dict]:
    """Same project and branch first; fall back to the base branch (DECISIONS D3)."""
    state = load_state(f"{job['project']}#{job['branch']}", scan_type)
    if not state and job.get("base_branch"):
        state = load_state(f"{job['project']}#{job['base_branch']}", scan_type)
    return state


def save_state(job: dict, scan_type: str, previous: dict[str, dict],
               statuses: dict[str, Status], current: dict) -> None:
    pb, ts = f"{job['project']}#{job['branch']}", now()
    with findings_table.batch_writer() as batch:
        for fp, status in statuses.items():
            item = dict(previous.get(fp, {}))
            item.update({"project_branch": pb, "fingerprint": fp, "scan_type": scan_type,
                         "status": status.value, "last_job_id": job["job_id"]})
            if fp in current:
                item.update({"finding": current[fp].to_dict(), "severity": current[fp].severity.name,
                             "last_seen": ts})
                item.setdefault("first_seen", ts)
            if status == Status.FIXED and previous.get(fp, {}).get("status") != Status.FIXED.value:
                item["fixed_at"] = ts
            if status == Status.REGRESSED:
                item.pop("fixed_at", None)
            batch.put_item(Item=item)


def process(bucket: str, key: str) -> None:
    _, job_id, filename = key.split("/", 2)
    scan_type = filename.split(".", 1)[0]
    job = jobs.get_item(Key={"job_id": job_id}).get("Item")
    if not job:
        raise RuntimeError(f"report for unknown job {job_id}")
    if scan_type not in job.get("scan_status", {}):
        log.warning("report %s names scan %r, which job %s never had; ignoring it", key, scan_type, job_id)
        return
    state = job["scan_status"][scan_type]
    if state in TERMINAL:
        # Duplicate S3 event, or a worker report arriving after the reaper's error report (D16).
        # A retry after a partial failure still lets the job status catch up.
        log.info("job %s %s is already %s, ignoring this report", job_id, scan_type, state)
        finish_job_if_done(job_id)
        return

    envelope = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    if envelope.get("error"):
        mark_failed(job, scan_type, envelope["error"])
        return

    current = {fingerprint(f): f for f in parse_envelope(envelope)}
    previous = baseline(job, scan_type)
    statuses = diff({fp: Status(i["status"]) for fp, i in previous.items()}, set(current))
    gate = evaluate_gate(current, statuses)
    save_state(job, scan_type, previous, statuses, current)

    sarif = to_sarif(list(current.values()), {fp: s.value for fp, s in statuses.items()})
    s3.put_object(Bucket=bucket, Key=f"reports/{job_id}/{scan_type}.sarif.json",
                  Body=json.dumps(sarif).encode(), ContentType="application/json",
                  ServerSideEncryption="AES256")

    counts = {s.value: sum(1 for fp, st in statuses.items() if st == s and fp in current) for s in Status}
    counts["FIXED"] = sum(1 for st in statuses.values() if st == Status.FIXED)
    if not finish_scan(job_id, scan_type, COMPLETED, "results", {
            "counts": counts, "gate_passed": gate.passed, "blocking": gate.blocking,
            "sarif_key": f"reports/{job_id}/{scan_type}.sarif.json"}):
        return

    if job.get("source") == "github" and scan_type == "sast":
        report_to_github(job, gate, counts)
    if not gate.passed:
        sns.publish(TopicArn=TOPIC_ARN, Subject=f"[USH] {gate.summary} in {job['project']}"[:100],
                    Message=f"Job {job_id} on {job['branch']} ({scan_type}): {gate.summary}.\n"
                            f"Review: {DASHBOARD_URL}/scans/{job_id}")


def finish_scan(job_id: str, scan_type: str, outcome: str, field: str, value) -> bool:
    """Move a scan to COMPLETED or FAILED unless it already finished. False means another report won."""
    try:
        jobs.update_item(
            Key={"job_id": job_id},
            UpdateExpression=f"SET scan_status.#t = :o, {field}.#t = :v, updated_at = :u",
            ConditionExpression="NOT scan_status.#t IN (:c, :f)",
            ExpressionAttributeNames={"#t": scan_type},
            ExpressionAttributeValues={":o": outcome, ":v": value, ":u": now(), ":c": COMPLETED, ":f": FAILED},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        log.info("job %s %s finished while this report was processed, leaving it", job_id, scan_type)
        return False
    finish_job_if_done(job_id)
    return True


def finish_job_if_done(job_id: str) -> None:
    job = jobs.get_item(Key={"job_id": job_id})["Item"]
    outcome = job_outcome(job.get("scan_status", {}))
    if outcome:
        jobs.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :s",
                         ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": outcome})


def mark_failed(job: dict, scan_type: str, error: str) -> None:
    if not finish_scan(job["job_id"], scan_type, FAILED, "errors", str(error)[:500]):
        return
    # The scan is already FAILED, so a retry would skip these: neither may stop the other.
    if job.get("source") == "github" and scan_type == "sast":
        report_failure_to_github(job)
    try:
        sns.publish(TopicArn=TOPIC_ARN, Subject=f"[USH] scan failed: {job['project']}"[:100],
                    Message=f"Job {job['job_id']} {scan_type} failed: {error}")
    except Exception:
        log.exception("could not send the failure alert for job %s", job["job_id"])


def report_to_github(job: dict, gate, counts: dict) -> None:
    try:
        token = github_token()
        link = f"{DASHBOARD_URL}/scans/{job['job_id']}" if DASHBOARD_URL else None
        github_client.post_commit_status(job["repo"], job["commit_sha"], token, gate.passed, gate.summary, link)
        if job.get("pr_number"):
            body = (f"**Unified Security Hub** SAST result: {gate.summary}\n\n"
                    f"New: {counts['NEW']}, Regressed: {counts['REGRESSED']}, Open: {counts['OPEN']}, "
                    f"Fixed: {counts['FIXED']}" + (f"\n\n[View details]({link})" if link else ""))
            github_client.post_pr_comment(job["repo"], int(job["pr_number"]), token, body)
    except Exception:
        log.exception("could not post GitHub status for job %s", job["job_id"])


def report_failure_to_github(job: dict) -> None:
    """A failed scan must not leave the PR waiting on a status that never comes.

    The status is public on the PR, so it carries no error detail (stop reasons can name images and accounts).
    """
    try:
        link = f"{DASHBOARD_URL}/scans/{job['job_id']}" if DASHBOARD_URL else None
        github_client.post_commit_status(job["repo"], job["commit_sha"], github_token(), False,
                                         "scan failed, details in the Unified Security Hub dashboard", link)
    except Exception:
        log.exception("could not post GitHub failure status for job %s", job["job_id"])


def handler(event, context):
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
        log.info("processing s3://%s/%s", bucket, key)
        process(bucket, key)
