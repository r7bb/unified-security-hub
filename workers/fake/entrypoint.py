"""Fake scanner (Rohit, tasks A4 and A7): proves the pipeline without a real scanner.

Contract (docs/CONTRACTS.md C1, C3): reads JOB_ID, SCAN_TYPE, BUCKET, REPORT_KEY, SCAN_TIMEOUT_SECONDS and
writes one envelope to s3://BUCKET/REPORT_KEY. FAKE_MODE, baked in at build time, picks the behaviour:
* report: write the Semgrep sample as a SAST report (an empty report for pentest), exit 0. A4's check.
* crash:  exit 1 without a report. The reaper must end the scan (A7).
* hang:   sleep well past the time box. The reaper must stop the task (A7).
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope

s3 = boto3.client("s3")


def sample_path() -> Path:
    """The image sets FAKE_SAMPLE; in the repo the sample is the shared test fixture."""
    if "FAKE_SAMPLE" in os.environ:
        return Path(os.environ["FAKE_SAMPLE"])
    return Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "semgrep.json"


def write_report(job_id: str, scan_type: str) -> None:
    reports = []
    if scan_type == "sast":
        reports = [{"tool": "semgrep", "tool_version": "fake", "output": json.loads(sample_path().read_text())}]
    envelope = build_envelope(job_id, scan_type, reports, started_at=datetime.now(timezone.utc).isoformat())
    try:
        s3.put_object(Bucket=os.environ["BUCKET"], Key=os.environ["REPORT_KEY"], IfNoneMatch="*",
                      Body=json.dumps(envelope).encode(), ContentType="application/json",
                      ServerSideEncryption="AES256")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise
        print("a report already exists (the reaper got there first), leaving it")


def main(mode: str) -> int:
    job_id, scan_type = os.environ["JOB_ID"], os.environ["SCAN_TYPE"]
    print(f"fake worker: job {job_id} {scan_type} mode {mode}")
    if mode == "report":
        write_report(job_id, scan_type)
        return 0
    if mode == "crash":
        return 1
    if mode == "hang":
        time.sleep(int(os.environ.get("SCAN_TIMEOUT_SECONDS", "600")) * 10)
        return 0
    raise ValueError(f"unknown FAKE_MODE {mode!r}: use report, crash or hang")


if __name__ == "__main__":
    sys.exit(main(os.environ.get("FAKE_MODE", "report")))
