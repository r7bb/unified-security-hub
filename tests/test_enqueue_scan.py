"""The enqueue script writes what the API writes for a scan, and its watcher stops at an end state or a deadline."""

import importlib.util
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from ush_core.jobs import COMPLETED, FAILED, QUEUED, RUNNING, scan_message

BUCKET = "ush-artifacts"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "enqueue_scan.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("enqueue_scan", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeJobs:
    """Returns each queued state in turn, then repeats the last one."""

    def __init__(self, states: list[tuple[str, str]]):
        self.states = states

    def get_item(self, **kwargs) -> dict:
        status, sast = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"Item": {"job_id": kwargs["Key"]["job_id"], "status": status, "scan_status": {"sast": sast}}}


class Clock:
    def __init__(self, step: float):
        self.t, self.step = 0.0, step

    def __call__(self) -> float:
        self.t += self.step
        return self.t


class Pages:
    def __init__(self, pages: list[dict]):
        self.pages = pages

    def paginate(self, **_kwargs) -> list[dict]:
        return self.pages


class FakeEcs:
    """Tasks and their job_id tags, in the shapes list_tasks and describe_tasks return."""

    def __init__(self, tags: dict[str, str | None]):
        self.tags = tags
        self.describe_batches: list[int] = []

    def get_paginator(self, _name: str) -> Pages:
        arns = list(self.tags)
        return Pages([{"taskArns": arns[:150]}, {"taskArns": arns[150:]}])

    def describe_tasks(self, **kwargs) -> dict:
        assert kwargs["include"] == ["TAGS"]
        self.describe_batches.append(len(kwargs["tasks"]))
        tasks = []
        for arn in kwargs["tasks"]:
            job_id = self.tags[arn]
            tasks.append({"taskArn": arn, "tags": [{"key": "job_id", "value": job_id}] if job_id else []})
        return {"tasks": tasks}


@pytest.fixture
def aws():
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        sqs = boto3.client("sqs", region_name="us-east-1")
        queue_url = sqs.create_queue(QueueName="ush_scan_queue")["QueueUrl"]
        ddb: Any = boto3.resource("dynamodb", region_name="us-east-1")  # boto3 ships no types
        jobs = ddb.create_table(TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
                                KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                                AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}])
        yield s3, jobs, sqs, queue_url


def test_enqueue_writes_the_job_its_source_and_the_scan_message(aws):
    script = _load_script()
    s3, jobs, sqs, queue_url = aws

    job = script.enqueue(s3, jobs, sqs, BUCKET, queue_url, "pipeline-check")

    stored = jobs.get_item(Key={"job_id": job["job_id"]})["Item"]
    assert stored["status"] == QUEUED and stored["scan_status"] == {"sast": QUEUED}
    assert stored["requester"] == "enqueue-script"
    body = s3.get_object(Bucket=BUCKET, Key=job["source_key"])["Body"].read()
    assert zipfile.ZipFile(io.BytesIO(body)).namelist() == ["app.py"]
    message = sqs.receive_message(QueueUrl=queue_url)["Messages"][0]
    assert json.loads(message["Body"]) == scan_message(job)


def test_duplicate_deliveries_send_the_same_message_again(aws):
    script = _load_script()
    s3, jobs, sqs, queue_url = aws

    job = script.enqueue(s3, jobs, sqs, BUCKET, queue_url, "pipeline-check", deliveries=2)

    bodies = [m["Body"] for m in sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10)["Messages"]]
    assert [json.loads(b) for b in bodies] == [scan_message(job)] * 2


def test_watch_reports_each_change_and_the_time_to_running():
    script = _load_script()
    lines: list[str] = []
    jobs = FakeJobs([(QUEUED, QUEUED), (QUEUED, QUEUED), (RUNNING, RUNNING), (COMPLETED, COMPLETED)])

    final, to_running = script.watch(jobs, "j1", timeout=60, report=lines.append, clock=Clock(5), pause=0)

    assert final["status"] == COMPLETED
    assert to_running == 15
    assert len(lines) == 3


def test_watch_waits_for_the_job_as_well_as_the_scan():
    script = _load_script()
    jobs = FakeJobs([(RUNNING, FAILED), (FAILED, FAILED)])

    final, _ = script.watch(jobs, "j1", timeout=60, report=lambda _line: None, clock=Clock(1), pause=0)

    assert final["status"] == FAILED


def test_watch_gives_up_at_the_deadline():
    script = _load_script()
    jobs = FakeJobs([(RUNNING, RUNNING)])

    with pytest.raises(script.ScanFailure, match="did not finish"):
        script.watch(jobs, "j1", timeout=10, report=lambda _line: None, clock=Clock(4), pause=0)


def test_watch_fails_clearly_when_the_job_is_missing():
    script = _load_script()
    missing = type("Missing", (), {"get_item": lambda self, **kwargs: {}})()

    with pytest.raises(script.ScanFailure, match="missing"):
        script.watch(missing, "j1", timeout=10, report=lambda _line: None, clock=Clock(1), pause=0)


def test_tasks_for_job_counts_only_tasks_tagged_with_the_job_in_batches_of_100():
    script = _load_script()
    tags: dict[str, str | None] = {f"arn:{i}": "other" for i in range(230)}
    tags.update({"arn:3": "j1", "arn:120": "j1", "arn:229": "j1", "arn:7": None})
    ecs = FakeEcs(tags)

    found = script.tasks_for_job(ecs, "ush_scans", "j1")

    assert found == ["arn:3", "arn:120", "arn:229"] * 2  # the fake lists the same tasks as RUNNING and STOPPED
    assert max(ecs.describe_batches) == 100


@pytest.mark.parametrize(("status", "expect", "tasks", "passed"), [
    (COMPLETED, "COMPLETED", 1, True),
    (FAILED, "COMPLETED", 1, False),
    (COMPLETED, "COMPLETED", 2, False),
    (COMPLETED, "COMPLETED", 0, False),
    (FAILED, "FAILED", 0, True),
])
def test_summary_passes_only_on_the_expected_state_with_at_most_one_task(status, expect, tasks, passed):
    script = _load_script()
    final = {"status": status, "results": {"sast": {"counts": {"NEW": 1}}}, "errors": {}}

    ok, lines = script.summary(final, expect, 2.0, tasks)

    assert ok is passed
    assert lines[-1].startswith("PASS" if passed else "FAIL")
