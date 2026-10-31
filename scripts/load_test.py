#!/usr/bin/env python3
"""A8 load test: a burst of SAST scans through the deployed API.

Runs against the ALB once the API is live (A5/A13), with the fake or real SAST image pushed:

    python scripts/load_test.py --url http://<alb dns>      # or: make load URL=http://<alb dns>

Each scan follows the dashboard flow from docs/CONTRACTS.md C6: create, upload a small zip to the presigned POST,
start, then poll until the job is COMPLETED or FAILED. It passes when the API's p95 latency over every call is at
most 300 ms and no job is lost (still unfinished at the timeout). The API key comes from USH_API_KEY or SSM.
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
Call = Callable[[str, str, dict | None], tuple[int, dict, float]]
Upload = Callable[[dict, bytes], None]


@dataclass
class Summary:
    latencies: list[float] = field(default_factory=list)
    outcomes: Counter = field(default_factory=Counter)
    lost: list[str] = field(default_factory=list)

    @property
    def p95(self) -> float:
        return percentile(self.latencies, 95)

    def passed(self, p95_limit: float) -> bool:
        return self.p95 <= p95_limit and not self.lost


def percentile(values: list[float], pct: float) -> float:
    """Nearest rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def sample_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("app/users.js", "db.query('SELECT * FROM users WHERE id=' + req.params.id)\n")
    return buf.getvalue()


def submit(call: Call, upload: Upload, project: str, summary: Summary) -> str:
    """Create, upload and start one scan, as the dashboard does."""
    status, body, seconds = call("POST", "/api/scans", {"project": project, "branch": "main", "scan_types": ["sast"],
                                                         "requester": "load-test"})
    summary.latencies.append(seconds)
    if status != 201:
        raise RuntimeError(f"create returned {status}: {body}")
    upload(body["upload"], sample_zip())
    status, started, seconds = call("POST", f"/api/scans/{body['job_id']}/start", None)
    summary.latencies.append(seconds)
    if status != 200:
        raise RuntimeError(f"start returned {status}: {started}")
    return body["job_id"]


def run(call: Call, upload: Upload, scans: int = 20, timeout: float = 900, poll_every: float = 5,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic) -> Summary:
    summary = Summary()
    project = f"load/{uuid.uuid4().hex[:8]}"
    with ThreadPoolExecutor(max_workers=scans) as pool:  # all at once: this is the burst
        pending = set(pool.map(lambda _: submit(call, upload, project, summary), range(scans)))
    deadline = now() + timeout
    while pending and now() < deadline:
        for job_id in sorted(pending):
            _, job, seconds = call("GET", f"/api/scans/{job_id}", None)
            summary.latencies.append(seconds)
            if job.get("status") in TERMINAL:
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
        return status, json.loads(raw or b"{}"), time.perf_counter() - started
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
    parser.add_argument("--scans", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=900, help="seconds for every job to finish")
    parser.add_argument("--p95-ms", type=float, default=300)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    key = os.environ.get("USH_API_KEY") or api_key_from_ssm("/ush/api_key", args.region)
    summary = run(http_call(args.url.rstrip("/"), key), presigned_post, args.scans, args.timeout)
    print(f"calls {len(summary.latencies)}, p95 {summary.p95 * 1000:.0f} ms, "
          f"max {max(summary.latencies) * 1000:.0f} ms, outcomes {dict(summary.outcomes)}, lost {summary.lost}")
    passed = summary.passed(args.p95_ms / 1000)
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
