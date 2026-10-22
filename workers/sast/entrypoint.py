"""SAST worker (OWNER: Allen, track B1). Runs as a Fargate task.

Contract (docs/CONTRACTS.md C1, C3):
  env  JOB_ID, BUCKET, SOURCE_KEY, REPORT_KEY
  in   s3://BUCKET/SOURCE_KEY  (zip)
  out  s3://BUCKET/REPORT_KEY  (raw envelope JSON)  -> triggers the processor

Rules: never execute submitted code, write only under /scratch, always write an
envelope (with "error" set on failure) so the job never hangs.
"""

import json
import os
import subprocess
from datetime import datetime, timezone

import boto3

from ush_core.envelope import build_envelope
from ush_core.safe_zip import safe_extract_or_clean

SCRATCH = "/scratch"
s3 = boto3.client("s3")


def run_semgrep(src: str) -> dict:
    # TODO(Allen): confirm the exact course scanner set and pin rule packs in the image.
    # --metrics=off and offline rules are required because the task has no internet (D4).
    out = subprocess.run(
        ["semgrep", "scan", "--json", "--metrics=off", "--config", "/rules", src],
        capture_output=True, text=True, timeout=600,
    )
    return {"tool": "semgrep", "output": json.loads(out.stdout or "{}")}


def run_gitleaks(src: str) -> dict:
    report = os.path.join(SCRATCH, "gitleaks.json")
    subprocess.run(["gitleaks", "detect", "--no-git", "--source", src, "--report-format", "json",
                    "--report-path", report, "--exit-code", "0", "--redact"], timeout=300, check=True)
    with open(report) as fh:
        return {"tool": "gitleaks", "output": json.load(fh)}


def main() -> None:
    job_id, bucket = os.environ["JOB_ID"], os.environ["BUCKET"]
    started = datetime.now(timezone.utc).isoformat()
    reports, error = [], None
    try:
        zip_path, src = os.path.join(SCRATCH, "source.zip"), os.path.join(SCRATCH, "src")
        s3.download_file(bucket, os.environ["SOURCE_KEY"], zip_path)
        safe_extract_or_clean(zip_path, src)
        reports = [run_semgrep(src), run_gitleaks(src)]
    except Exception as exc:  # report every failure, never crash silently
        error = f"{type(exc).__name__}: {exc}"
    envelope = build_envelope(job_id, "sast", reports, started_at=started, error=error)
    s3.put_object(Bucket=bucket, Key=os.environ["REPORT_KEY"], Body=json.dumps(envelope).encode(),
                  ContentType="application/json", ServerSideEncryption="AES256")


if __name__ == "__main__":
    main()
