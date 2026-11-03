"""B1 worker lifecycle: hostile archives, deadlines and first-writer-wins reports, without live AWS."""

import importlib.util
import io
import json
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from ush_core.normalize import parse_envelope

JOB_ID = "3c2b1a0f-9e8d-4c7b-8a69-5f4e3d2c1b0a"
BUCKET = "ush-artifacts"
SOURCE = f"uploads/{JOB_ID}/source.zip"
REPORT = f"reports/{JOB_ID}/sast.raw.json"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def worker(monkeypatch, tmp_path):
    with mock_aws():
        for key, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                           "AWS_SECRET_ACCESS_KEY": "testing", "JOB_ID": JOB_ID, "BUCKET": BUCKET,
                           "SOURCE_KEY": SOURCE, "REPORT_KEY": REPORT, "SCAN_TIMEOUT_SECONDS": "600"}.items():
            monkeypatch.setenv(key, value)
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        spec = importlib.util.spec_from_file_location("sast_worker", ROOT / "workers/sast/entrypoint.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, "SCRATCH", str(tmp_path))
        yield module


def source(worker, name="app.py", contents="raise RuntimeError('submitted code must never execute')"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, contents)
    worker.s3.put_object(Bucket=BUCKET, Key=SOURCE, Body=buffer.getvalue())


def report(worker):
    return json.loads(worker.s3.get_object(Bucket=BUCKET, Key=REPORT)["Body"].read())


def adapters(worker, monkeypatch):
    sample = json.loads((ROOT / "tests/fixtures/semgrep.json").read_text())
    monkeypatch.setattr(worker, "run_semgrep", lambda src: {"tool": "semgrep", "output": sample})
    monkeypatch.setattr(worker, "run_gitleaks", lambda src: {"tool": "gitleaks", "output": []})


def test_safe_source_yields_a_processor_readable_envelope_without_executing_source(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    assert worker.main() is None
    envelope = report(worker)
    assert envelope["job_id"] == JOB_ID and envelope["scan_type"] == "sast"
    assert "error" not in envelope
    assert len(parse_envelope(envelope)) == 1


def test_hostile_archive_is_rejected_before_scanners_and_its_name_is_not_disclosed(worker, monkeypatch):
    source(worker, "../private-credential")
    monkeypatch.setattr(worker, "run_semgrep", lambda src: pytest.fail("unsafe source reached scanner"))
    worker.main()
    envelope = report(worker)
    assert envelope["error"] == "Source archive failed safety validation"
    assert "private-credential" not in json.dumps(envelope)
    assert not (Path(worker.SCRATCH) / "src").exists()


def test_scanner_failure_does_not_disclose_output_or_exception_text(worker, monkeypatch):
    source(worker)

    def broken(src):
        raise ValueError("private-credential in scanner output")

    monkeypatch.setattr(worker, "run_semgrep", broken)
    worker.main()
    envelope = report(worker)
    assert envelope["error"] == "SAST worker could not complete the scan"
    assert envelope["reports"] == []
    assert "private-credential" not in json.dumps(envelope)


def test_deadline_interrupts_the_scan_and_writes_error_then_restores_signal_handler(worker, monkeypatch):
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", "1")
    previous = signal.getsignal(signal.SIGALRM)
    monkeypatch.setattr(worker, "scan_source", lambda bucket, key: time.sleep(20))
    worker.main()
    assert report(worker)["error"] == "SAST scan exceeded its time limit"
    assert signal.getsignal(signal.SIGALRM) == previous
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0


@pytest.mark.parametrize("seconds", ["0", "-1", "bad"])
def test_invalid_timeout_writes_error_without_scanning(worker, monkeypatch, seconds):
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", seconds)
    monkeypatch.setattr(worker, "scan_source", lambda *args: pytest.fail("invalid timeout reached scanner"))
    worker.main()
    assert report(worker)["error"] == "SAST worker could not complete the scan"


def test_worker_cannot_replace_a_reaper_report(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    original = b'{"error":"reaper ended this scan"}'
    worker.s3.put_object(Bucket=BUCKET, Key=REPORT, Body=original)
    worker.main()
    assert worker.s3.get_object(Bucket=BUCKET, Key=REPORT)["Body"].read() == original


def test_duplicate_worker_delivery_preserves_the_first_report(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    worker.main()
    first = report(worker)
    worker.main()
    assert report(worker) == first


@pytest.mark.parametrize("conflicts", [1, 3])
def test_conditional_write_conflicts_are_retried_with_the_same_body_and_a_bound(worker, monkeypatch, conflicts):
    put = worker.s3.put_object
    attempts = []

    def conflict(**kwargs):
        attempts.append(kwargs)
        if len(attempts) <= conflicts:
            raise ClientError({"Error": {"Code": "ConditionalRequestConflict"}}, "PutObject")
        return put(**kwargs)

    monkeypatch.setattr(worker.s3, "put_object", conflict)
    envelope = {"job_id": JOB_ID, "error": "fixture"}
    if conflicts == 3:
        with pytest.raises(ClientError):
            worker.write_report(BUCKET, REPORT, envelope)
        assert len(attempts) == 3
    else:
        worker.write_report(BUCKET, REPORT, envelope)
        assert len(attempts) == 2
        assert report(worker) == envelope
    assert all(a["IfNoneMatch"] == "*" and a["Body"] == attempts[0]["Body"] for a in attempts)


def test_storage_permission_failure_is_not_swallowed_or_retried(worker, monkeypatch):
    attempts = []

    def denied(**kwargs):
        attempts.append(kwargs)
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")

    monkeypatch.setattr(worker.s3, "put_object", denied)
    with pytest.raises(ClientError):
        worker.write_report(BUCKET, REPORT, {"job_id": JOB_ID})
    assert len(attempts) == 1


def test_failed_scanner_exit_is_not_treated_as_an_empty_clean_report(worker):
    with pytest.raises(subprocess.CalledProcessError):
        worker.run_command([sys.executable, "-c", "raise SystemExit(2)"])


def test_timeout_kills_scanner_descendants(worker, monkeypatch):
    marker = Path(worker.SCRATCH) / "child.pid"
    # This trusted fixture program is the scanner, never the submitted source.
    program = ("import subprocess,sys,time,pathlib; "
               "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)']); "
               "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(20)")
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", "1")
    monkeypatch.setattr(worker, "scan_source",
                        lambda bucket, key: worker.run_command([sys.executable, "-c", program, str(marker)]))
    worker.main()
    assert report(worker)["error"] == "SAST scan exceeded its time limit"
    pid = int(marker.read_text())
    # A dead process can remain a zombie until init reaps it; it must not be running.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not state or state.startswith("Z"):
            break
        time.sleep(0.01)
    else:
        pytest.fail("scanner descendant survived the deadline")
