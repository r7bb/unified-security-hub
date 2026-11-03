"""SAST worker (B1): bounded scanning and one C3 report per job.

The Semgrep/Gitleaks adapters remain placeholders until the course scanner arrives (D12).
Submitted source is extracted and analyzed, never executed, imported, built or installed.
"""

import json
import logging
import os
import signal
import subprocess
from datetime import datetime, timezone

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope
from ush_core.safe_zip import UnsafeArchiveError, safe_extract_or_clean

SCRATCH = "/scratch"
WRITE_ATTEMPTS = 3
s3 = boto3.client("s3")
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def scan_expired(signum: int, frame: object) -> None:
    """Interrupt download, extraction or scanner execution when the job's time box ends."""
    raise TimeoutError("scan time limit exceeded")


def run_command(command: list[str]) -> str:
    """Kill the scanner's entire process group when the worker is interrupted.

    Commands come only from the baked-in adapter, never from submitted source or job data.
    Scanner output is captured rather than sent to logs, which may otherwise expose secrets.
    """
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as process:
        try:
            stdout, _ = process.communicate()
        except BaseException:
            # The scanner may have spawned child processes; killing only its parent leaves them scanning.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)
        return stdout


def run_semgrep(src: str) -> dict:
    # TODO(B1): replace the placeholder adapters with the course scanner and its native parser (D12).
    output = run_command(["semgrep", "scan", "--json", "--metrics=off", "--config", "/rules", src])
    return {"tool": "semgrep", "output": json.loads(output)}


def run_gitleaks(src: str) -> dict:
    report = os.path.join(SCRATCH, "gitleaks.json")
    run_command(["gitleaks", "detect", "--no-git", "--source", src, "--report-format", "json",
                 "--report-path", report, "--exit-code", "0", "--redact"])
    with open(report) as fh:
        return {"tool": "gitleaks", "output": json.load(fh)}


def scan_source(bucket: str, source_key: str) -> list[dict]:
    """Download, validate and scan entirely within the worker's writable scratch directory."""
    zip_path, src = os.path.join(SCRATCH, "source.zip"), os.path.join(SCRATCH, "src")
    s3.download_file(bucket, source_key, zip_path, Config=TransferConfig(use_threads=False))
    safe_extract_or_clean(zip_path, src)
    return [run_semgrep(src), run_gitleaks(src)]


def write_report(bucket: str, key: str, envelope: dict) -> None:
    """First report wins, including a reaper report. Retry only S3's conditional-write conflict."""
    payload = json.dumps(envelope).encode()
    for attempt in range(WRITE_ATTEMPTS):
        try:
            s3.put_object(Bucket=bucket, Key=key, Body=payload, ContentType="application/json",
                          ServerSideEncryption="AES256", IfNoneMatch="*")
            return
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "PreconditionFailed":
                log.info("job %s sast report already exists; preserving it", envelope["job_id"])
                return
            if code != "ConditionalRequestConflict" or attempt == WRITE_ATTEMPTS - 1:
                raise


def main() -> None:
    job_id, bucket = os.environ["JOB_ID"], os.environ["BUCKET"]
    started = datetime.now(timezone.utc).isoformat()
    reports, error = [], None
    # Disable the scan timer before uploading; a storage failure must exit nonzero for the reaper.
    previous_handler = signal.signal(signal.SIGALRM, scan_expired)
    try:
        seconds = int(os.environ.get("SCAN_TIMEOUT_SECONDS", "600"))
        if seconds <= 0:
            raise ValueError("invalid timeout")
        signal.setitimer(signal.ITIMER_REAL, seconds)
        reports = scan_source(bucket, os.environ["SOURCE_KEY"])
    except TimeoutError:
        error = "SAST scan exceeded its time limit"
    except UnsafeArchiveError:
        error = "Source archive failed safety validation"
    except Exception:
        # Exception text, filenames and scanner output may contain credentials or attacker-controlled strings.
        error = "SAST worker could not complete the scan"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
    envelope = build_envelope(job_id, "sast", reports, started_at=started, error=error)
    write_report(bucket, os.environ["REPORT_KEY"], envelope)
    log.info("job %s sast report handled (%s)", job_id, "error" if error else "success")


if __name__ == "__main__":
    main()
