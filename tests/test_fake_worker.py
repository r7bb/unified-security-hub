"""A4 fake worker: a canned report for the end to end check, and crash or hang modes for A7's AWS check."""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws

from ush_core.normalize import parse_envelope

BUCKET = "ush-artifacts"
JOB_ID = "3c2b1a0f-9e8d-4c7b-8a69-5f4e3d2c1b0a"
KEY = f"reports/{JOB_ID}/sast.raw.json"
ENTRYPOINT = Path(__file__).resolve().parents[1] / "workers" / "fake" / "entrypoint.py"


@pytest.fixture
def worker(monkeypatch):
    with mock_aws():
        for key, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                           "AWS_SECRET_ACCESS_KEY": "testing", "JOB_ID": JOB_ID, "SCAN_TYPE": "sast",
                           "BUCKET": BUCKET, "REPORT_KEY": KEY, "SCAN_TIMEOUT_SECONDS": "600"}.items():
            monkeypatch.setenv(key, value)
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        spec = importlib.util.spec_from_file_location("fake_worker", ENTRYPOINT)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        yield module


def _report(worker) -> dict:
    return json.loads(worker.s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read())


def test_report_mode_writes_an_envelope_the_processor_can_parse(worker):
    assert worker.main("report") == 0
    envelope = _report(worker)
    assert (envelope["job_id"], envelope["scan_type"]) == (JOB_ID, "sast")
    assert len(parse_envelope(envelope)) == 1


def test_an_existing_report_is_never_overwritten(worker):
    worker.s3.put_object(Bucket=BUCKET, Key=KEY, Body=b'{"from": "reaper"}')
    assert worker.main("report") == 0
    assert _report(worker) == {"from": "reaper"}


def test_crash_mode_exits_1_without_a_report(worker):
    assert worker.main("crash") == 1
    assert worker.s3.list_objects_v2(Bucket=BUCKET).get("KeyCount") == 0


def test_hang_mode_sleeps_past_the_point_where_the_reaper_stops_it(worker, monkeypatch):
    slept = []
    monkeypatch.setattr(worker, "time", SimpleNamespace(sleep=slept.append))  # only this module's sleep
    worker.main("hang")
    assert slept and slept[0] > 600 + 300  # time box plus the reaper's grace


def test_an_unknown_mode_is_refused(worker):
    with pytest.raises(ValueError):
        worker.main("explode")
