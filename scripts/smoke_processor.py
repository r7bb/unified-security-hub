#!/usr/bin/env python3
"""A3 smoke test: the processor turns a canned SAST report into findings, SARIF and a COMPLETED job.

Runs against the deployed stack (Learner Lab credentials, after `make apply`):

    python scripts/smoke_processor.py        # or: make smoke

It creates two jobs on a fresh project, uploads the Semgrep sample from tests/fixtures as each job's raw report,
waits for the processor (triggered by the S3 event), and checks the findings rows, the SARIF file and the COMPLETED
status. The second run must report zero NEW findings. Exits 1 on any failure.

Each run is real: the first one finds a new high severity issue, so the alert topic sends one email per run.
The `smoke/...` jobs, findings, reports and SARIF files stay behind so you can inspect them.
"""

import argparse
import json
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from ush_core.envelope import build_envelope  # noqa: E402
from ush_core.jobs import COMPLETED, RUNNING, TERMINAL, new_job_item  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "semgrep.json"
BRANCH = "main"


class SmokeFailure(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def put_job(jobs: Any, project: str) -> dict:
    """A job that looks like one the dispatcher already started, so the processor accepts its report."""
    job = new_job_item(job_id=str(uuid.uuid4()), project=project, branch=BRANCH, scan_types=["sast"],
                       requester="smoke", source="dashboard", status=RUNNING, created_at=now())
    job["scan_status"] = {"sast": RUNNING}
    jobs.put_item(Item=job)
    return job


def upload_report(s3: Any, bucket: str, job_id: str) -> str:
    report = {"tool": "semgrep", "tool_version": "smoke", "output": json.loads(SAMPLE.read_text())}
    envelope = build_envelope(job_id, "sast", [report], started_at=now())
    key = f"reports/{job_id}/sast.raw.json"
    s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(envelope).encode(), ContentType="application/json",
                  ServerSideEncryption="AES256")
    return key


def wait_for_scan(jobs: Any, job_id: str, timeout: float) -> dict:
    """Wait for the scan and the job: the processor finishes them in two separate writes."""
    deadline = time.monotonic() + timeout
    while True:
        job = jobs.get_item(Key={"job_id": job_id}, ConsistentRead=True)["Item"]
        if job["scan_status"]["sast"] in TERMINAL and job["status"] in TERMINAL:
            return job
        if time.monotonic() > deadline:
            raise SmokeFailure(f"job {job_id}: the processor did not finish within {timeout:.0f} s")
        time.sleep(1)


def check(s3: Any, findings: Any, bucket: str, job: dict) -> dict[str, int]:
    """Everything A3 promises for one run. Returns the NEW, OPEN, FIXED... counts."""
    job_id = job["job_id"]
    if job["scan_status"]["sast"] != COMPLETED or job["status"] != COMPLETED:
        raise SmokeFailure(f"job {job_id} ended {job['status']}: {job.get('errors', {}).get('sast', 'no error')}")
    results = job["results"]["sast"]
    sarif = json.loads(s3.get_object(Bucket=bucket, Key=results["sarif_key"])["Body"].read())
    if sarif.get("version") != "2.1.0" or not sarif["runs"][0]["results"]:
        raise SmokeFailure(f"job {job_id}: SARIF at {results['sarif_key']} is not a 2.1.0 report with results")
    rows = findings.query(KeyConditionExpression=Key("project_branch").eq(f"{job['project']}#{BRANCH}"))["Items"]
    if not rows:
        raise SmokeFailure(f"job {job_id}: no findings rows for {job['project']}#{BRANCH}")
    return {status: int(count) for status, count in results["counts"].items()}


def run(s3: Any, jobs: Any, findings: Any, bucket: str, timeout: float = 90,
        process_report: Callable[[str, str], None] | None = None, pause: float = 2) -> list[dict[str, int]]:
    """Two runs on a fresh project. process_report lets tests call the processor; on AWS the S3 event does.

    The pause between runs gives the first run's findings time to settle, since the processor reads its baseline
    with an eventually consistent query.
    """
    project = f"smoke/{uuid.uuid4().hex[:8]}"
    counts = []
    for attempt in range(2):
        if attempt:
            time.sleep(pause)
        job = put_job(jobs, project)
        key = upload_report(s3, bucket, job["job_id"])
        if process_report:
            process_report(bucket, key)
        counts.append(check(s3, findings, bucket, wait_for_scan(jobs, job["job_id"], timeout)))
    if counts[0].get("NEW", 0) < 1:
        raise SmokeFailure(f"first run found no NEW findings: {counts[0]}")
    if counts[1].get("NEW", 0) != 0:
        raise SmokeFailure(f"second run on unchanged code found NEW findings: {counts[1]}")
    return counts


def terraform_bucket() -> str:
    out = subprocess.run(["terraform", f"-chdir={ROOT / 'infra' / 'terraform'}", "output", "-raw", "bucket"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SmokeFailure("no bucket: pass --bucket or run `make init` and `make apply` first")
    return out.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="A3 smoke test for the processor on the deployed stack")
    parser.add_argument("--bucket", help="artifacts bucket (default: terraform output)")
    parser.add_argument("--prefix", default="ush", help="resource name prefix (default: ush)")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--timeout", type=float, default=90, help="seconds to wait for each run")
    args = parser.parse_args()
    try:
        bucket = args.bucket or terraform_bucket()
        ddb: Any = boto3.resource("dynamodb", region_name=args.region)  # boto3 ships no types
        counts = run(boto3.client("s3", region_name=args.region), ddb.Table(f"{args.prefix}_jobs"),
                     ddb.Table(f"{args.prefix}_findings"), bucket, args.timeout)
    except SmokeFailure as exc:
        print(f"FAIL: {exc}")
        return 1
    print(f"PASS: first run {counts[0]}, second run {counts[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
