#!/usr/bin/env python3
"""A8 load test: a burst of SAST scans through the deployed API.

Runs against the ALB once the API is live (A5/A13), with the fake or real SAST image pushed:

    python scripts/load_test.py --url http://<alb dns>      # or: make load URL=http://<alb dns>

Each scan follows the dashboard flow from docs/CONTRACTS.md C6: create, upload a small zip to the presigned POST,
start, then poll until the job is COMPLETED or FAILED. It passes when the p95 latency of the burst (the create and
start calls) is at most 300 ms, no call errors, no job is lost (unfinished at the timeout), and at least 95 percent
of the scans complete. Poll latency is reported but does not decide the result: the number of polls depends on
how long scans take. The API key comes from USH_API_KEY or SSM.
"""

import argparse
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

TERMINAL = ("COMPLETED", "FAILED")
COMPLETION_TARGET = 0.95  # proposal: scan jobs completed in testing, none lost, 95 percent or more
Call = Callable[[str, str, dict | None], tuple[int, dict, float]]
Upload = Callable[[dict, bytes], None]


@dataclass
class Summary:
    scans: int = 0
    burst: list[float] = field(default_factory=list)  # create and start calls
    polls: list[float] = field(default_factory=list)
    outcomes: Counter = field(default_factory=Counter)
    lost: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def burst_p95(self) -> float:
        return percentile(self.burst, 95)

    @property
    def poll_p95(self) -> float:
        return percentile(self.polls, 95)

    def passed(self, p95_limit: float) -> bool:
        completed = self.outcomes.get("COMPLETED", 0)
        return (bool(self.burst) and self.burst_p95 <= p95_limit and not self.errors and not self.lost
                and completed >= COMPLETION_TARGET * self.scans)


def percentile(values: list[float], pct: float) -> float:
    """Nearest rank percentile; 0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def sample_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("app/users.js", "db.query('SELECT * FROM users WHERE id=' + req.params.id)\n")
    return buf.getvalue()


def submit(call: Call, upload: Upload, project: str, summary: Summary) -> str | None:
    """Create, upload and start one scan, as the dashboard does. Records a failure instead of raising."""
    status, body, seconds = call("POST", "/api/scans", {"project": project, "branch": "main", "scan_types": ["sast"],
                                                         "requester": "load-test"})
    summary.burst.append(seconds)
    if status != 201:
        summary.errors.append(f"create returned {status}: {body}")
        return None
    try:
        upload(body["upload"], sample_zip())
    except OSError as exc:  # urllib's HTTPError and URLError are OSErrors
        summary.errors.append(f"upload for {body['job_id']} failed: {exc}")
        return None
    status, started, seconds = call("POST", f"/api/scans/{body['job_id']}/start", None)
    summary.burst.append(seconds)
    if status != 200:
        summary.errors.append(f"start for {body['job_id']} returned {status}: {started}")
        return None
    return body["job_id"]


def run(call: Call, upload: Upload, scans: int = 20, timeout: float = 900, poll_every: float = 5,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic) -> Summary:
    summary = Summary(scans=scans)
    project = f"load/{uuid.uuid4().hex[:8]}"
    with ThreadPoolExecutor(max_workers=scans) as pool:  # all at once: this is the burst
        pending = {job_id for job_id in pool.map(lambda _: submit(call, upload, project, summary), range(scans))
                   if job_id}
    deadline = now() + timeout
    while pending and now() < deadline:
        for job_id in sorted(pending):
            status, job, seconds = call("GET", f"/api/scans/{job_id}", None)
            summary.polls.append(seconds)
            if status != 200:
                summary.errors.append(f"poll for {job_id} returned {status}: {job}")
            elif job.get("status") in TERMINAL:
                summary.outcomes[job["status"]] += 1
                pending.discard(job_id)
        if pending:
            sleep(poll_every)
    summary.lost = sorted(pending)
    return summary


def http_call(base_url: str, api_key: str) -> Call:
    def call(method: str, path: str, body: dict | None) -> tuple[int, dict, float]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{base_url}{path}", data=data, method=method,
                                     headers={"X-API-Key": api_key, "Content-Type": "application/json"})
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except OSError as exc:  # connection refused, reset or timed out: a result, not a crash
            return 0, {"error": str(exc)}, time.perf_counter() - started
        seconds = time.perf_counter() - started
        try:
            return status, json.loads(raw or b"{}"), seconds
        except ValueError:  # an ALB error page is HTML
            return status, {"raw": raw[:200].decode(errors="replace")}, seconds
    return call


def presigned_post(upload: dict, data: bytes) -> None:
    """multipart/form-data upload to S3 with the presigned fields, file last as S3 requires."""
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in upload["fields"].items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="source.zip"\r\n'
                 "Content-Type: application/zip\r\n\r\n".encode() + data + f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(upload["url"], data=b"".join(parts), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60):
        pass


def api_key_from_ssm(name: str, region: str) -> str:
    import boto3

    return boto3.client("ssm", region_name=region).get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def main() -> int:
    parser = argparse.ArgumentParser(description="A8 load test: a burst of SAST scans through the deployed API")
    parser.add_argument("--url", required=True, help="the dashboard_url Terraform output, http://<alb dns>")
    parser.add_argument("--scans", type=int, default=20, choices=range(1, 201), metavar="1..200")
    parser.add_argument("--timeout", type=float, default=900, help="seconds for every job to finish")
    parser.add_argument("--p95-ms", type=float, default=300)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    key = os.environ.get("USH_API_KEY") or api_key_from_ssm("/ush/api_key", args.region)
    summary = run(http_call(args.url.rstrip("/"), key), presigned_post, args.scans, args.timeout)
    print(f"burst: {len(summary.burst)} calls, p95 {summary.burst_p95 * 1000:.0f} ms (limit {args.p95_ms:.0f})")
    print(f"polls: {len(summary.polls)} calls, p95 {summary.poll_p95 * 1000:.0f} ms (reported only)")
    print(f"outcomes {dict(summary.outcomes)}, lost {summary.lost}")
    for error in summary.errors:
        print(f"error: {error}")
    passed = summary.passed(args.p95_ms / 1000)
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
