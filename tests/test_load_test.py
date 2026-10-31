"""A8 load test script: drives the C6 scan flow and judges p95 and lost jobs (fake API, no AWS)."""

import importlib.util
import itertools
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "load_test.py"


@pytest.fixture
def load(monkeypatch):
    spec = importlib.util.spec_from_file_location("load_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


class FakeApi:
    """Answers like the C6 routes. Jobs finish after `polls_to_finish` reads; `stuck` ones never do."""

    def __init__(self, latency: float = 0.05, polls_to_finish: int = 2, stuck: int = 0):
        self.latency, self.polls_to_finish, self.stuck = latency, polls_to_finish, stuck
        self.ids = itertools.count(1)
        self.reads: dict[str, int] = {}
        self.uploads: list[str] = []
        self.started: list[str] = []

    def call(self, method, path, body: dict | None = None):
        if method == "POST" and path == "/api/scans":
            assert body is not None
            assert body["scan_types"] == ["sast"] and body["project"].startswith("load/")
            job_id = f"job-{next(self.ids)}"
            self.reads[job_id] = 0
            return 201, {"job_id": job_id, "upload": {"url": "https://bucket", "fields": {"key": job_id}}}, self.latency
        if method == "POST" and path.endswith("/start"):
            self.started.append(path.split("/")[3])
            return 200, {"status": "QUEUED"}, self.latency
        job_id = path.rsplit("/", 1)[1]
        self.reads[job_id] += 1
        done = self.reads[job_id] >= self.polls_to_finish and int(job_id.split("-")[1]) > self.stuck
        return 200, {"job_id": job_id, "status": "COMPLETED" if done else "RUNNING"}, self.latency

    def upload(self, upload, data):
        assert data[:2] == b"PK"  # a real zip
        self.uploads.append(upload["fields"]["key"])


def test_a_healthy_burst_passes(load):
    api = FakeApi()
    summary = load.run(api.call, api.upload, scans=20, timeout=60, poll_every=0, sleep=lambda s: None)
    assert len(api.uploads) == len(api.started) == 20
    assert summary.outcomes == {"COMPLETED": 20} and summary.lost == []
    assert summary.p95 == pytest.approx(0.05)
    assert summary.passed(p95_limit=0.3)


def test_slow_api_fails_on_p95(load):
    api = FakeApi(latency=0.5)
    summary = load.run(api.call, api.upload, scans=5, timeout=60, poll_every=0, sleep=lambda s: None)
    assert not summary.passed(p95_limit=0.3)


def test_a_job_that_never_finishes_is_lost(load):
    api = FakeApi(stuck=1)
    clock = itertools.count(0, 10)
    summary = load.run(api.call, api.upload, scans=3, timeout=30, poll_every=10, sleep=lambda s: None,
                       now=lambda: next(clock))
    assert summary.lost == ["job-1"]
    assert not summary.passed(p95_limit=0.3)


@pytest.mark.parametrize("values, expected", [([1.0], 1.0), ([float(i) for i in range(1, 101)], 95.0),
                                              ([3.0, 1.0, 2.0], 3.0)])
def test_p95_is_the_nearest_rank(load, values, expected):
    assert load.percentile(values, 95) == expected


@pytest.fixture
def local_server():
    """A local HTTP server that records requests, standing in for the ALB and S3."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 (http.server naming)
            seen.append({"method": "GET", "path": self.path, "key": self.headers["X-API-Key"]})
            self._answer(200, b'{"status": "RUNNING"}')

        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append({"method": "POST", "path": self.path, "type": self.headers["Content-Type"], "body": body})
            self._answer(404 if self.path == "/missing" else 204, b"")

        def log_message(self, format, *args):  # noqa: A002 (base class name)
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()
    server.server_close()


def test_http_call_sends_the_api_key_and_reads_errors(load, local_server):
    url, seen = local_server
    call = load.http_call(url, "k3y")
    status, body, seconds = call("GET", "/api/scans/j1", None)
    assert (status, body, seen[0]["key"]) == (200, {"status": "RUNNING"}, "k3y") and seconds >= 0
    assert call("POST", "/missing", {"a": 1})[0] == 404


def test_presigned_post_sends_the_fields_then_the_file(load, local_server):
    url, seen = local_server
    load.presigned_post({"url": f"{url}/bucket", "fields": {"key": "uploads/j1/source.zip", "policy": "p"}},
                        load.sample_zip())
    body = seen[0]["body"]
    assert seen[0]["type"].startswith("multipart/form-data; boundary=")
    assert body.index(b'name="key"') < body.index(b'name="policy"') < body.index(b'name="file"')
    assert b"uploads/j1/source.zip" in body and b"PK" in body
