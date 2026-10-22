"""The raw report envelope every worker writes to S3 (docs/CONTRACTS.md C3)."""

from datetime import datetime, timezone


def build_envelope(job_id: str, scan_type: str, reports: list[dict], *, started_at: str,
                   error: str | None = None) -> dict:
    """reports: [{"tool": "semgrep", "tool_version": "1.x", "output": <native JSON>}]"""
    env = {
        "schema": "ush.raw/v1",
        "job_id": job_id,
        "scan_type": scan_type,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "reports": reports,
    }
    if error:
        env["error"] = error
    return env
