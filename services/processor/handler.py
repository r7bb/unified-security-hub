"""Processor Lambda: S3 raw report -> SARIF, fingerprints, lifecycle, gate, alerts.

Triggered by s3:ObjectCreated on reports/{job_id}/{scan_type}.raw.json.
Contracts: docs/CONTRACTS.md (C3 raw envelope, C4 tables).
"""

import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Key

from ush_core.fingerprint import fingerprint
from ush_core.lifecycle import Status, diff, evaluate_gate
from ush_core.normalize import parse_envelope, to_sarif

import github_client

log = logging.getLogger()
log.setLevel(logging.INFO)

s3 = boto3.client("s3")
sns = boto3.client("sns")
ssm = boto3.client("ssm")
ddb = boto3.resource("dynamodb")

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
    if job.get("scan_status", {}).get(scan_type) == "COMPLETED":
        log.info("job %s %s already processed, skipping duplicate event", job_id, scan_type)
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
    jobs.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET scan_status.#t = :c, results.#t = :r, updated_at = :u",
        ExpressionAttributeNames={"#t": scan_type},
        ExpressionAttributeValues={":c": "COMPLETED", ":u": now(), ":r": {
            "counts": counts, "gate_passed": gate.passed, "blocking": gate.blocking,
            "sarif_key": f"reports/{job_id}/{scan_type}.sarif.json"}},
    )
    finish_job_if_done(job_id)

    if job.get("source") == "github" and scan_type == "sast":
        report_to_github(job, gate, counts)
    if not gate.passed:
        sns.publish(TopicArn=TOPIC_ARN, Subject=f"[USH] {gate.summary} in {job['project']}"[:100],
                    Message=f"Job {job_id} on {job['branch']} ({scan_type}): {gate.summary}.\n"
                            f"Review: {DASHBOARD_URL}/scans/{job_id}")


def finish_job_if_done(job_id: str) -> None:
    job = jobs.get_item(Key={"job_id": job_id})["Item"]
    states = set(job.get("scan_status", {}).values())
    if states <= {"COMPLETED", "FAILED"}:
        jobs.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :s",
                         ExpressionAttributeNames={"#s": "status"},
                         ExpressionAttributeValues={":s": "FAILED" if "FAILED" in states else "COMPLETED"})


def mark_failed(job: dict, scan_type: str, error: str) -> None:
    jobs.update_item(Key={"job_id": job["job_id"]},
                     UpdateExpression="SET scan_status.#t = :f, errors.#t = :e",
                     ExpressionAttributeNames={"#t": scan_type},
                     ExpressionAttributeValues={":f": "FAILED", ":e": str(error)[:500]})
    finish_job_if_done(job["job_id"])
    sns.publish(TopicArn=TOPIC_ARN, Subject=f"[USH] scan failed: {job['project']}"[:100],
                Message=f"Job {job['job_id']} {scan_type} failed: {error}")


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


def handler(event, context):
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
        log.info("processing s3://%s/%s", bucket, key)
        process(bucket, key)
