"""Dispatcher: each scan starts at most one Fargate task (D17), whatever SQS delivers twice."""

import json

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

JOB_ID = "0b6c3f1e-2d4a-4c8e-9f10-123456789abc"
ENV = {
    "CLUSTER": "ush_scans", "QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123456789012/ush_scan_queue",
    "JOBS_TABLE": "ush_jobs", "BUCKET": "ush-artifacts", "SUBNETS": "subnet-a,subnet-b",
    "MAX_CONCURRENT_SCANS": "4", "SAST_TASK_DEF": "arn:sast", "PENTEST_TASK_DEF": "arn:pentest",
    "SAST_SG": "sg-sast", "PENTEST_SG": "sg-pentest",
}


class FakeEcs:
    """RunTask honours clientToken the way ECS does: the same token returns the same task."""

    def __init__(self, running: int = 0):
        self.calls: list[dict] = []
        self.by_token: dict[str, str] = {}
        self.running = running
        self.on_run_task = None

    def run_task(self, **kwargs):
        self.calls.append(kwargs)
        token = kwargs.get("clientToken") or f"no-token-{len(self.calls)}"
        if self.on_run_task:
            hook, self.on_run_task = self.on_run_task, None
            hook()
        arn = self.by_token.setdefault(token, f"arn:aws:ecs:task/{len(self.by_token) + 1}")
        return {"tasks": [{"taskArn": arn}], "failures": []}

    def get_paginator(self, name):
        running = self.running

        class Pages:
            def paginate(self, **kwargs):
                return [{"taskArns": [f"t{i}" for i in range(running)]}]

        return Pages()

    @property
    def tasks_started(self) -> set[str]:
        return set(self.by_token.values())


class FakeSqs:
    def __init__(self):
        self.sent: list[dict] = []

    def send_message(self, **kwargs):
        self.sent.append(kwargs)


@pytest.fixture
def dispatcher(monkeypatch):
    with mock_aws():
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
        )
        module = load_lambda("dispatcher", ENV, monkeypatch)
        module.ecs, module.sqs = FakeEcs(), FakeSqs()
        module.jobs.put_item(Item={"job_id": JOB_ID, "status": "QUEUED", "scan_status": {"sast": "QUEUED"},
                                   "task_arns": {}})
        yield module


def _message() -> dict:
    return {"job_id": JOB_ID, "scan_types": ["sast"], "source_key": f"uploads/{JOB_ID}/source.zip"}


def _job(dispatcher) -> dict:
    return dispatcher.jobs.get_item(Key={"job_id": JOB_ID})["Item"]


def test_a_queued_scan_starts_one_task_and_is_running(dispatcher):
    dispatcher.dispatch(_message())
    job = _job(dispatcher)
    assert len(dispatcher.ecs.tasks_started) == 1
    assert job["scan_status"]["sast"] == "RUNNING"
    assert job["status"] == "RUNNING"
    assert job["task_arns"]["sast"] in dispatcher.ecs.tasks_started


def test_run_task_gets_an_idempotency_token_per_scan(dispatcher):
    dispatcher.dispatch(_message())
    token = dispatcher.ecs.calls[0]["clientToken"]
    assert token == f"{JOB_ID}:sast"
    assert len(token) <= 64


def test_two_concurrent_deliveries_start_one_task(dispatcher):
    # The second copy of the message arrives while the first is inside RunTask.
    dispatcher.ecs.on_run_task = lambda: dispatcher.dispatch(_message())
    dispatcher.dispatch(_message())
    assert len(dispatcher.ecs.tasks_started) == 1
    assert _job(dispatcher)["scan_status"]["sast"] == "RUNNING"


def test_a_crash_after_run_task_does_not_start_a_second_task(dispatcher, monkeypatch):
    real_update = dispatcher.jobs.update_item

    def crash_on_running(**kwargs):
        if ":r" in kwargs.get("ExpressionAttributeValues", {}):
            raise RuntimeError("Lambda timed out before saving the task ARN")
        return real_update(**kwargs)

    monkeypatch.setattr(dispatcher.jobs, "update_item", crash_on_running)
    with pytest.raises(RuntimeError):
        dispatcher.dispatch(_message())
    monkeypatch.setattr(dispatcher.jobs, "update_item", real_update)

    dispatcher.dispatch(_message())  # SQS redelivers the message
    job = _job(dispatcher)
    assert len(dispatcher.ecs.tasks_started) == 1
    assert job["scan_status"]["sast"] == "RUNNING"
    assert job["task_arns"]["sast"] in dispatcher.ecs.tasks_started


@pytest.mark.parametrize("state", ["RUNNING", "COMPLETED", "FAILED"])
def test_scans_past_starting_are_never_relaunched(dispatcher, state):
    dispatcher.jobs.update_item(Key={"job_id": JOB_ID}, UpdateExpression="SET scan_status.sast = :s",
                                ExpressionAttributeValues={":s": state})
    dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls == []
    assert _job(dispatcher)["scan_status"]["sast"] == state


def test_cap_reached_defers_without_claiming(dispatcher):
    dispatcher.ecs.running = 4
    dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls == []
    assert _job(dispatcher)["scan_status"]["sast"] == "QUEUED"
    sent = dispatcher.sqs.sent[0]
    assert json.loads(sent["MessageBody"])["deferrals"] == 1
    assert sent["DelaySeconds"] == 30
