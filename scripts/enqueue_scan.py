#!/usr/bin/env python3
"""Queue one SAST scan without the API and watch it to an end state (A4, A7, B3).

Runs against the deployed stack (Learner Lab credentials, after `make apply`):

    python scripts/enqueue_scan.py                   # expects COMPLETED (A4, fake worker in report mode)
    python scripts/enqueue_scan.py --expect FAILED   # A7: crash or hang builds, or an image that cannot be pulled

It does what the API does for a dashboard scan: writes a QUEUED job, uploads a small source zip to the job's
source_key and sends the scan message (docs/CONTRACTS.md C2, C4). Then it prints each state change with the
seconds since submit, and the time from submit to RUNNING. Exits 0 when the job ends in the expected state.
"""

import argparse
import io
import json
import subprocess
import sys
import time
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from ush_core.jobs import QUEUED, RUNNING, TERMINAL, new_job_item, scan_message  # noqa: E402

# A request-derived SQL query, which the B1 rule pack flags, so a real SAST run shows a finding.
# The fake worker ignores the source. Submitted code is only scanned, never run.
SAMPLE_SOURCE = (
    "from flask import request\n\n\n"
    "def user(cursor):\n"
    "    cursor.execute(\"SELECT * FROM users WHERE name='\" + request.args.get(\"name\") + \"'\")\n"
)


POLL_SECONDS = 2
# A second delivery can reach the dispatcher after the first task ended; wait this long before counting tasks.
DUPLICATE_SETTLE_SECONDS = 30
TERRAFORM_TIMEOUT_SECONDS = 60


class ScanFailure(Exception):
    """The scan could not be queued or watched, or ended differently from what was expected."""


def now() -> str:
    """The ISO 8601 UTC timestamp the API writes."""
    return datetime.now(UTC).isoformat()


def source_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("app.py", SAMPLE_SOURCE)
    return buf.getvalue()


def enqueue(s3: Any, jobs: Any, sqs: Any, bucket: str, queue_url: str, project: str,
            deliveries: int = 1) -> dict[str, Any]:
    """Write the job, upload its source, then send the message, so the dispatcher never sees a missing zip.

    deliveries > 1 sends the same message again, as SQS may (A11): the job must still start one task.
    """
    job = new_job_item(job_id=str(uuid.uuid4()), project=project, branch="main", scan_types=["sast"],
                       requester="enqueue-script", source="dashboard", status=QUEUED, created_at=now())
    jobs.put_item(Item=job)
    s3.put_object(Bucket=bucket, Key=job["source_key"], Body=source_zip(), ContentType="application/zip",
                  ServerSideEncryption="AES256")
    for _ in range(deliveries):
        sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(scan_message(job)))
    return job


def watch(jobs: Any, job_id: str, timeout: float, report: Callable[[str], None] = print,
          clock: Callable[[], float] = time.monotonic, pause: float = POLL_SECONDS) -> tuple[dict, float | None]:
    """Poll the job until it and its scan end. Returns the final item and the seconds from submit to RUNNING."""
    start, seen, to_running = clock(), None, None
    while True:
        job = jobs.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")
        if not job or "sast" not in job.get("scan_status", {}):
            raise ScanFailure(f"job {job_id} is missing or has no sast scan")
        elapsed = clock() - start
        state = (job["status"], job["scan_status"]["sast"])
        if state != seen:
            report(f"{elapsed:6.1f} s  job {state[0]:<16} sast {state[1]}")
            seen = state
        if to_running is None and state[1] in (RUNNING, *TERMINAL):
            to_running = elapsed
        if state[0] in TERMINAL and state[1] in TERMINAL:
            return job, to_running
        if elapsed > timeout:
            raise ScanFailure(f"job {job_id} did not finish within {timeout:.0f} s (last state {state})")
        time.sleep(pause)


def tasks_for_job(ecs: Any, cluster: str, job_id: str) -> list[str]:
    """ARNs of the tasks the dispatcher tagged with this job, running or recently stopped (ECS keeps about an hour)."""
    arns = []
    for status in ("RUNNING", "STOPPED"):
        for page in ecs.get_paginator("list_tasks").paginate(cluster=cluster, desiredStatus=status):
            arns.extend(page["taskArns"])
    found = []
    for i in range(0, len(arns), 100):
        for task in ecs.describe_tasks(cluster=cluster, tasks=arns[i:i + 100], include=["TAGS"])["tasks"]:
            if {"key": "job_id", "value": job_id} in task.get("tags", []):
                found.append(task["taskArn"])
    return found


def summary(final: dict, expect: str, to_running: float | None, task_count: int) -> tuple[bool, list[str]]:
    """Whether the run passed, and the lines to print about it."""
    lines = [f"submit to RUNNING: {to_running:.1f} s" if to_running is not None else "never reached RUNNING",
             f"tasks started for this job: {task_count}"]
    if final["status"] != expect:
        lines.append(f"FAIL: expected {expect}, got {final['status']}: {final.get('errors', {}).get('sast', '')}")
        return False, lines
    if task_count > 1:
        lines.append(f"FAIL: {task_count} tasks ran for one scan")
        return False, lines
    if expect == "COMPLETED" and task_count == 0:
        # A failed launch can start no task, but a completed scan always ran one.
        lines.append("FAIL: no task tagged with this job was found")
        return False, lines
    counts = {k: int(v) for k, v in final.get("results", {}).get("sast", {}).get("counts", {}).items()}
    lines.append(f"PASS: job ended {final['status']} ({final.get('errors', {}).get('sast') or counts})")
    return True, lines


def terraform_output(name: str) -> str:
    try:
        out = subprocess.run(["terraform", f"-chdir={ROOT / 'infra' / 'terraform'}", "output", "-raw", name],
                             capture_output=True, text=True, check=False, timeout=TERRAFORM_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanFailure(f"could not run terraform: {exc}") from exc
    if out.returncode != 0:
        raise ScanFailure(f"no terraform output {name!r}: run `make init` and `make apply` first ({out.stderr.strip()})")
    return out.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Queue one SAST scan without the API and watch it")
    parser.add_argument("--expect", choices=["COMPLETED", "FAILED"], default="COMPLETED")
    parser.add_argument("--project", default="pipeline-check", help="project name for the job (default: %(default)s)")
    parser.add_argument("--prefix", default="ush", help="resource name prefix (default: ush)")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--timeout", type=float, default=900, help="seconds to wait (default: %(default)s)")
    parser.add_argument("--deliveries", type=int, default=1, choices=range(1, 6),
                        help="send the scan message this many times (A11 duplicate delivery check)")
    args = parser.parse_args()
    try:
        bucket, queue_url = terraform_output("bucket"), terraform_output("queue_url")
        ddb: Any = boto3.resource("dynamodb", region_name=args.region)  # boto3 ships no types
        jobs = ddb.Table(f"{args.prefix}_jobs")
        job = enqueue(boto3.client("s3", region_name=args.region), jobs, boto3.client("sqs", region_name=args.region),
                      bucket, queue_url, args.project, args.deliveries)
        print(f"queued job {job['job_id']} ({args.deliveries} deliveries)")
        final, to_running = watch(jobs, job["job_id"], args.timeout)
        if args.deliveries > 1:
            time.sleep(DUPLICATE_SETTLE_SECONDS)
        tasks = tasks_for_job(boto3.client("ecs", region_name=args.region), f"{args.prefix}_scans", job["job_id"])
    except ScanFailure as exc:
        print(f"FAIL: {exc}")
        return 1
    except (BotoCoreError, ClientError) as exc:
        print(f"FAIL: AWS call failed (expired Learner Lab credentials?): {exc}")
        return 1
    passed, lines = summary(final, args.expect, to_running, len(tasks))
    print("\n".join(lines))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
