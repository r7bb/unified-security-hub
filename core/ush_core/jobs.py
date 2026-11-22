"""Scan and job states, and when a scan has run too long (docs/DECISIONS.md D16).

Per scan: QUEUED, STARTING, RUNNING, then COMPLETED or FAILED. Terminal states never
change. The reaper Lambda uses these rules to fail scans that crashed, never started,
waited too long for a free slot, or ran past their time box; the processor uses them to finish a job.
"""

from dataclasses import dataclass
from datetime import datetime

QUEUED, STARTING, RUNNING, COMPLETED, FAILED = "QUEUED", "STARTING", "RUNNING", "COMPLETED", "FAILED"
IN_FLIGHT = frozenset({STARTING, RUNNING})
TERMINAL = frozenset({COMPLETED, FAILED})
FETCHING_SOURCE = "FETCHING_SOURCE"


@dataclass(frozen=True)
class Timeouts:
    scan: dict[str, int]  # seconds per scan type, the worker's own time box
    grace: int  # extra seconds before the reaper stops a task that ignored its time box
    start: int  # seconds a scan may stay STARTING
    fetch: int  # seconds a job may stay FETCHING_SOURCE
    queue: int  # seconds a scan may wait QUEUED for a free slot; longer than the dispatcher's own give-up time


def job_outcome(scan_status: dict[str, str]) -> str | None:
    """COMPLETED or FAILED once every scan has finished, otherwise None."""
    states = set(scan_status.values())
    if not states or not states <= TERMINAL:
        return None
    return FAILED if FAILED in states else COMPLETED


def stop_reason(detail: dict) -> str:
    """A readable reason from the detail of an ECS Task State Change event."""
    container = (detail.get("containers") or [{}])[0]
    code = detail.get("stopCode", "unknown")
    exit_code = container.get("exitCode")
    head = f"task stopped ({code}, exit code {exit_code})" if exit_code is not None else f"task stopped ({code})"
    why = detail.get("stoppedReason") or container.get("reason")
    return f"{head}: {why}" if why else head


def _age(timestamp: str, now: datetime) -> float:
    return (now - datetime.fromisoformat(timestamp)).total_seconds()


def overdue(job: dict, now: datetime, limits: Timeouts) -> list[tuple[str, str, str | None]]:
    """Scans the reaper should fail now, as (scan_type, reason, task ARN to stop or None)."""
    if job.get("status") == FETCHING_SOURCE:
        if _age(job["updated_at"], now) > limits.fetch:
            reason = f"source download did not finish within {limits.fetch} s"
            return [(t, reason, None) for t, s in job.get("scan_status", {}).items() if s not in TERMINAL]
        return []

    found = []
    # An AWAITING_UPLOAD job's scans are QUEUED but not on the queue yet. The reaper's own query skips those jobs too.
    dispatched = job.get("status") in (QUEUED, RUNNING)
    for scan_type, state in job.get("scan_status", {}).items():
        if state == QUEUED:
            # updated_at is set when the job is queued; later writes only move it later, so this never fails early.
            if dispatched and _age(job["updated_at"], now) > limits.queue:
                found.append((scan_type, f"not started within {limits.queue} s of being queued", None))
            continue
        started = job.get("started_at", {}).get(scan_type)
        if state not in IN_FLIGHT or not started:
            continue
        age = _age(started, now)
        if state == STARTING and age > limits.start:
            found.append((scan_type, f"task did not start within {limits.start} s", None))
        elif state == RUNNING and age > limits.scan[scan_type] + limits.grace:
            reason = f"ran past its time box of {limits.scan[scan_type]} s"
            found.append((scan_type, reason, job.get("task_arns", {}).get(scan_type)))
    return found


def new_job_item(*, job_id: str, project: str, branch: str, scan_types: list[str], requester: str, source: str,
                 status: str, created_at: str, **extra) -> dict:
    """A jobs table item (docs/CONTRACTS.md C4). Extra fields that are None are left out.

    Every job names who asked for it and when (threat model T3), so neither may be blank.
    """
    if not requester.strip():
        raise ValueError("a job needs a requester")
    if not created_at:
        raise ValueError("a job needs a created_at timestamp")
    item = {
        "job_id": job_id, "project": project, "branch": branch,
        "project_branch": f"{project}#{branch}", "scan_types": scan_types,
        "requester": requester, "source": source, "status": status,
        "scan_status": {t: QUEUED for t in scan_types},
        "task_arns": {}, "started_at": {}, "results": {}, "errors": {},
        "created_at": created_at, "updated_at": created_at,
        **{k: v for k, v in extra.items() if v is not None},
    }
    if "sast" in scan_types:
        item["source_key"] = f"uploads/{job_id}/source.zip"
    return item


def scan_message(job: dict) -> dict:
    """The SQS message for a job (docs/CONTRACTS.md C2)."""
    msg = {"job_id": job["job_id"], "scan_types": job["scan_types"]}
    if "sast" in job["scan_types"]:
        msg["source_key"] = job["source_key"]
    if "pentest" in job["scan_types"]:
        msg["target_url"] = job["target_url"]
    return msg
