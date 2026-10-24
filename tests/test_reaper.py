"""Reaper (D16): a scan whose task died, never started, or overran gets an error report, never a silent RUNNING."""

import json
from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

JOB_ID = "5f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f"
BUCKET = "ush-artifacts"
REPORT = f"reports/{JOB_ID}/sast.raw.json"
ENV = {"CLUSTER": "ush_scans", "JOBS_TABLE": "ush_jobs", "BUCKET": BUCKET,
       "SAST_TIMEOUT_SECONDS": "600", "PENTEST_TIMEOUT_SECONDS": "1800"}


class FakeEcs:
    def __init__(self):
        self.stopped: list[dict] = []

    def stop_task(self, **kwargs):
        self.stopped.append(kwargs)


@pytest.fixture
def reaper(monkeypatch):
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
        )
        module = load_lambda("reaper", ENV, monkeypatch)
        module.ecs = FakeEcs()
        yield module


def _stopped(exit_code: int | None = 1, stop_code: str = "EssentialContainerExited", reason: str = "",
             env: dict | None = None) -> dict:
    container = {"name": "sast"} if exit_code is None else {"name": "sast", "exitCode": exit_code}
    environment = env if env is not None else {"JOB_ID": JOB_ID, "SCAN_TYPE": "sast", "REPORT_KEY": REPORT}
    return {"detail-type": "ECS Task State Change", "source": "aws.ecs", "detail": {
        "lastStatus": "STOPPED", "stopCode": stop_code, "stoppedReason": reason, "containers": [container],
        "taskArn": "arn:aws:ecs:task/1",
        "overrides": {"containerOverrides": [{"name": "sast", "environment": [
            {"name": k, "value": v} for k, v in environment.items()]}]},
    }}


def _report(reaper) -> dict | None:
    try:
        return json.loads(reaper.s3.get_object(Bucket=BUCKET, Key=REPORT)["Body"].read())
    except reaper.s3.exceptions.NoSuchKey:
        return None


def test_a_crash_without_a_report_gets_an_error_report(reaper):
    reaper.handler(_stopped(exit_code=1, reason="Essential container in task exited"), None)
    report = _report(reaper)
    assert report["job_id"] == JOB_ID and report["scan_type"] == "sast"
    assert "exit code 1" in report["error"]
    assert report["reports"] == []


def test_out_of_memory_is_named_in_the_error(reaper):
    reaper.handler(_stopped(exit_code=137, reason="OutOfMemoryError: Container killed due to memory usage"), None)
    assert "exit code 137" in _report(reaper)["error"]
    assert "OutOfMemoryError" in _report(reaper)["error"]


def test_a_task_that_never_started_gets_an_error_report(reaper):
    reaper.handler(_stopped(exit_code=None, stop_code="TaskFailedToStart",
                            reason="CannotPullContainerError: pull image manifest has been retried"), None)
    assert "TaskFailedToStart" in _report(reaper)["error"]


def test_a_clean_exit_without_a_report_is_still_an_error(reaper):
    reaper.handler(_stopped(exit_code=0), None)
    assert "no report" in _report(reaper)["error"]


def test_a_report_the_worker_wrote_is_never_replaced(reaper):
    reaper.s3.put_object(Bucket=BUCKET, Key=REPORT, Body=b'{"from": "worker"}')
    reaper.handler(_stopped(exit_code=1), None)
    assert _report(reaper) == {"from": "worker"}


def test_tasks_that_are_not_scans_are_ignored(reaper):
    reaper.handler(_stopped(env={}), None)
    assert reaper.s3.list_objects_v2(Bucket=BUCKET).get("KeyCount") == 0


def _ago(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


def _put_job(reaper, **fields) -> None:
    job = {"job_id": JOB_ID, "status": "RUNNING", "scan_status": {"sast": "RUNNING"}, "task_arns": {},
           "started_at": {}, "created_at": _ago(60), "updated_at": _ago(60), **fields}
    reaper.jobs.put_item(Item=job)


SWEEP = {"detail-type": "Scheduled Event", "source": "aws.events", "detail": {}}


def test_sweep_stops_and_reports_a_scan_past_its_time_box(reaper):
    _put_job(reaper, started_at={"sast": _ago(600 + 301)}, task_arns={"sast": "arn:aws:ecs:task/9"})
    reaper.handler(SWEEP, None)
    assert reaper.ecs.stopped[0]["task"] == "arn:aws:ecs:task/9"
    assert reaper.ecs.stopped[0]["cluster"] == "ush_scans"
    assert "time box" in _report(reaper)["error"]


def test_sweep_leaves_a_scan_inside_its_time_box(reaper):
    _put_job(reaper, started_at={"sast": _ago(120)}, task_arns={"sast": "arn:aws:ecs:task/9"})
    reaper.handler(SWEEP, None)
    assert reaper.ecs.stopped == []
    assert _report(reaper) is None


def test_sweep_reports_a_scan_stuck_starting(reaper):
    _put_job(reaper, status="QUEUED", scan_status={"sast": "STARTING"}, started_at={"sast": _ago(601)})
    reaper.handler(SWEEP, None)
    assert reaper.ecs.stopped == []
    assert "did not start" in _report(reaper)["error"]


def test_sweep_reports_a_job_stuck_fetching_source(reaper):
    _put_job(reaper, status="FETCHING_SOURCE", scan_status={"sast": "QUEUED"}, updated_at=_ago(901))
    reaper.handler(SWEEP, None)
    assert "source download" in _report(reaper)["error"]


def test_sweep_ignores_finished_jobs(reaper):
    _put_job(reaper, status="COMPLETED", scan_status={"sast": "COMPLETED"}, started_at={"sast": _ago(9999)})
    reaper.handler(SWEEP, None)
    assert reaper.ecs.stopped == [] and _report(reaper) is None
