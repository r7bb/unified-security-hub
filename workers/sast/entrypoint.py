"""SAST worker (B1): bounded scanning and one C3 report per job.

Runs pinned Semgrep/Gitleaks binaries against bundled offline rules (D12, D22).
Submitted source is extracted and analyzed, never executed, imported, built or installed.
"""

import hashlib
import json
import logging
import os
import signal
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

from ush_core.envelope import build_envelope
from ush_core.fingerprint import normalize_snippet
from ush_core.normalize import parse_gitleaks, parse_semgrep
from ush_core.safe_zip import UnsafeArchiveError, safe_extract_or_clean

SCRATCH = "/scratch"
WRITE_ATTEMPTS = 3
MAX_SNIPPET_LINES = 200
s3 = boto3.client("s3")
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ScanDeadlineExceeded(Exception):
    """A worker deadline, distinct from retryable network/socket timeouts."""


def scan_expired(signum: int, frame: object) -> None:
    """Interrupt download, extraction or scanner execution when the job's time box ends."""
    raise ScanDeadlineExceeded("scan time limit exceeded")


def run_command(command: list[str], *, cwd: str | None = None) -> str:
    """Kill the scanner's entire process group when the worker is interrupted.

    Commands come only from the baked-in adapter, never from submitted source or job data.
    Scanner output is captured rather than sent to logs, which may otherwise expose secrets.
    """
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True, cwd=cwd) as process:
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


def relative_file(value: str) -> str:
    """Accept only a source-relative scanner location for stable finding fingerprints."""
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        raise ValueError("invalid scanner path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("scanner path escaped source")
    return str(path)


def code_digest(src: str, relative: str, start: int, end: int, cache: dict[str, list[str]]) -> str:
    """A digest of the flagged lines, standing in for the snippet in the finding's fingerprint (D9).

    Semgrep OSS reports every snippet as "requires login", so without this two different findings of one rule in
    one file would share a fingerprint, and a new one beside a suppressed one would pass the PR gate. Only the
    digest leaves the worker; the source text never does. Reading the extracted file is analysis, not execution.
    """
    root = Path(src).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("scanner location is not a source file")
    if relative not in cache:
        cache[relative] = path.read_text(errors="replace").splitlines()
    lines = cache[relative]
    if start > len(lines):
        raise ValueError("scanner line is outside the file")
    flagged = "\n".join(lines[start - 1:min(end, start + MAX_SNIPPET_LINES - 1, len(lines))])
    return "sha256:" + hashlib.sha256(normalize_snippet(flagged).encode()).hexdigest()


def run_semgrep(src: str) -> dict:
    output = json.loads(run_command([
        "semgrep", "scan", "--json", "--oss-only", "--metrics=off", "--disable-version-check",
        "--config", "/rules/semgrep.yml", "--no-git-ignore", "--x-ignore-semgrepignore-files",
        "--disable-nosem", "--no-rewrite-rule-ids", "--strict", "--jobs", "1",
        "--max-target-bytes", "52428800", ".",
    ], cwd=src))
    if not isinstance(output, dict) or not isinstance(output.get("results"), list) or output.get("errors"):
        raise ValueError("invalid or incomplete Semgrep report")
    if not isinstance(output.get("version"), str) or not output["version"]:
        raise ValueError("missing Semgrep version")
    # Keep only finding metadata. Source lines and metavariables can contain credentials.
    rows, cache = [], {}
    for row in output["results"]:
        extra = row["extra"]
        if not isinstance(row["check_id"], str) or extra["severity"] not in {"ERROR", "WARNING", "INFO"}:
            raise ValueError("invalid Semgrep finding")
        if not isinstance(extra["message"], str):
            raise ValueError("invalid Semgrep message")
        cwe = extra.get("metadata", {}).get("cwe", [])
        if not isinstance(cwe, (str, list)) or (isinstance(cwe, list) and not all(isinstance(c, str) for c in cwe)):
            raise ValueError("invalid Semgrep CWE")
        line = row["start"]["line"]
        if type(line) is not int or line < 1:
            raise ValueError("invalid scanner line")
        end = row.get("end", {}).get("line", line)
        end = end if type(end) is int and end >= line else line
        relative = relative_file(row["path"])
        rows.append({"check_id": row["check_id"], "path": relative, "start": {"line": line},
                     "extra": {"message": extra["message"], "severity": extra["severity"], "metadata": {"cwe": cwe},
                               "lines": code_digest(src, relative, line, end, cache)}})
    safe_output = {"results": rows}
    parse_semgrep(safe_output)  # validate against the processor's existing parser before uploading
    return {"tool": "semgrep", "tool_version": output["version"], "output": safe_output}


@contextmanager
def neutralize_uploaded_ignore(src: str) -> Iterator[dict[str, str]]:
    """Gitleaks always loads source/.gitleaksignore, even with an explicit ignore path.

    Move that policy file to a fresh ordinary text filename for the scan, preserving its
    contents for secret detection. Map any finding back to the original source filename.
    """
    original = Path(src) / ".gitleaksignore"
    if not original.is_file():
        yield {}
        return
    descriptor, name = tempfile.mkstemp(prefix="ush-policy-", suffix=".txt", dir=src)
    os.close(descriptor)
    temporary = Path(name)
    original.replace(temporary)
    try:
        yield {temporary.name: original.name}
    finally:
        temporary.replace(original)


def run_gitleaks(src: str) -> dict:
    report = os.path.join(SCRATCH, "gitleaks.json")
    with neutralize_uploaded_ignore(src) as aliases:
        run_command(["gitleaks", "dir", ".", "--config", "/rules/gitleaks.toml", "--gitleaks-ignore-path",
                     "/rules/.gitleaksignore", "--ignore-gitleaks-allow", "--report-format", "json",
                     "--report-path", report, "--exit-code", "0", "--redact=100", "--no-banner"], cwd=src)
        with open(report) as fh:
            output = json.load(fh)
        if not isinstance(output, list):
            raise ValueError("invalid Gitleaks report")
        rows = []
        for row in output:
            line = row["StartLine"]
            if type(line) is not int or line < 1 or not isinstance(row["RuleID"], str):
                raise ValueError("invalid Gitleaks finding")
            if not isinstance(row["Description"], str):
                raise ValueError("invalid Gitleaks description")
            filename = relative_file(row["File"])
            rows.append({"RuleID": row["RuleID"], "Description": row["Description"],
                         "File": aliases.get(filename, filename), "StartLine": line})
    parse_gitleaks(rows)
    version = run_command(["gitleaks", "version"]).strip()
    if not version:
        raise ValueError("missing Gitleaks version")
    return {"tool": "gitleaks", "tool_version": version, "output": rows}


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
    except ScanDeadlineExceeded:
        error = "SAST scan exceeded its time limit"
    except UnsafeArchiveError:
        error = "Source archive failed safety validation"
    except Exception as exc:
        # Exception text, filenames and scanner output may contain credentials or attacker-controlled strings.
        # The class name never does, and without it a failed scan cannot be debugged from CloudWatch.
        log.warning("job %s sast scan failed: %s", job_id, type(exc).__name__)
        error = "SAST worker could not complete the scan"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
    envelope = build_envelope(job_id, "sast", reports, started_at=started, error=error)
    write_report(bucket, os.environ["REPORT_KEY"], envelope)
    log.info("job %s sast report handled (%s)", job_id, "error" if error else "success")


def entrypoint() -> int:
    """Keep fatal storage/configuration exception text out of container logs; let the reaper act."""
    try:
        main()
    except Exception:
        log.error("job %s sast worker could not deliver its report", os.environ.get("JOB_ID", "unknown"))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(entrypoint())
