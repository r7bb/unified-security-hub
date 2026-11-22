"""Dispatcher: each scan starts at most one Fargate task (D17), whatever SQS delivers twice."""

import json
from datetime import datetime, timedelta, timezone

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
    "SAST_TIMEOUT_SECONDS": "600", "PENTEST_TIMEOUT_SECONDS": "1800",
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
                                   "task_arns": {}, "started_at": {}})
        yield module


def _message() -> dict:
    return {"job_id": JOB_ID, "scan_types": ["sast"], "source_key": f"uploads/{JOB_ID}/source.zip"}


def _job(dispatcher) -> dict:
    return dispatcher.jobs.get_item(Key={"job_id": JOB_ID})["Item"]


def _set(dispatcher, **fields) -> None:
    """Set fields on the job. `scan_status__sast` means the nested path scan_status.sast."""
    parts, names, values = [], {}, {}
    for i, (name, value) in enumerate(fields.items()):
        top, *rest = name.split("__")
        names[f"#f{i}"] = top
        parts.append(".".join([f"#f{i}", *rest]) + f" = :v{i}")
        values[f":v{i}"] = value
    dispatcher.jobs.update_item(Key={"job_id": JOB_ID}, UpdateExpression="SET " + ", ".join(parts),
                                ExpressionAttributeNames=names, ExpressionAttributeValues=values)


def _ago(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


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


def test_the_claim_records_when_the_scan_started(dispatcher):
    dispatcher.dispatch(_message())
    started = datetime.fromisoformat(_job(dispatcher)["started_at"]["sast"])
    assert abs((datetime.now(timezone.utc) - started).total_seconds()) < 60


def test_two_concurrent_deliveries_call_run_task_once(dispatcher):
    # The second copy of the message arrives while the first is inside RunTask: it must not rely on the token.
    dispatcher.ecs.on_run_task = lambda: dispatcher.dispatch(_message())
    dispatcher.dispatch(_message())
    assert len(dispatcher.ecs.calls) == 1
    assert _job(dispatcher)["scan_status"]["sast"] == "RUNNING"


def test_a_delivery_that_loses_the_claim_does_not_call_run_task(dispatcher, monkeypatch):
    # B read QUEUED, then A claimed, ran and finished the scan before B tried to claim.
    stale = _job(dispatcher)
    _set(dispatcher, scan_status__sast="COMPLETED")
    monkeypatch.setattr(dispatcher.jobs, "get_item", lambda **kwargs: {"Item": stale})
    dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls == []


def test_a_fresh_starting_scan_belongs_to_another_invocation(dispatcher):
    _set(dispatcher, scan_status__sast="STARTING", started_at__sast=_ago(5))
    dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls == []


def test_a_crash_after_run_task_reuses_the_same_task_on_redelivery(dispatcher, monkeypatch):
    def crash(*args):
        raise RuntimeError("Lambda timed out before saving the task ARN")

    monkeypatch.setattr(dispatcher, "mark_running", crash)
    with pytest.raises(RuntimeError):
        dispatcher.dispatch(_message())
    monkeypatch.undo()

    # SQS redelivers after the visibility timeout, long after the dispatcher's own timeout.
    _set(dispatcher, started_at__sast=_ago(dispatcher.RETRY_STARTING_AFTER + 1))
    dispatcher.dispatch(_message())
    job = _job(dispatcher)
    assert len(dispatcher.ecs.tasks_started) == 1
    assert dispatcher.ecs.calls[0]["clientToken"] == dispatcher.ecs.calls[1]["clientToken"]
    assert job["scan_status"]["sast"] == "RUNNING"
    assert job["task_arns"]["sast"] in dispatcher.ecs.tasks_started


def test_a_stale_starting_scan_is_relaunched_even_when_new_scans_must_wait(dispatcher):
    _set(dispatcher, scan_status__sast="STARTING", started_at__sast=_ago(dispatcher.RETRY_STARTING_AFTER + 1),
         scan_status__pentest="QUEUED")
    dispatcher.ecs.running = 4
    message = {**_message(), "scan_types": ["sast", "pentest"], "target_url": "http://10.20.1.10:3000"}
    dispatcher.dispatch(message)
    job = _job(dispatcher)
    assert [c["clientToken"] for c in dispatcher.ecs.calls] == [f"{JOB_ID}:sast"]
    assert job["scan_status"] == {"sast": "RUNNING", "pentest": "QUEUED"}
    assert json.loads(dispatcher.sqs.sent[0]["MessageBody"])["deferrals"] == 1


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
    assert dispatcher.DEFER_SECONDS <= sent["DelaySeconds"] <= dispatcher.DEFER_SECONDS + dispatcher.DEFER_JITTER


def test_later_deferrals_wait_the_same_short_time(dispatcher):
    """Found on AWS: a delay that grew with each deferral left free slots idle while every message waited."""
    dispatcher.ecs.running = 4
    dispatcher.dispatch({**_message(), "deferrals": 9})
    sent = dispatcher.sqs.sent[0]
    assert sent["DelaySeconds"] <= dispatcher.DEFER_SECONDS + dispatcher.DEFER_JITTER
    assert json.loads(sent["MessageBody"])["deferrals"] == 10


def test_deferral_gives_up_by_time_not_by_count(dispatcher):
    _set(dispatcher, updated_at=_ago(60))
    dispatcher.ecs.running = 4
    dispatcher.dispatch({**_message(), "deferrals": 500})
    assert len(dispatcher.sqs.sent) == 1


def test_a_scan_queued_longer_than_the_limit_is_never_claimed_even_with_a_free_slot(dispatcher):
    """The reaper may fail it on the same clock; launching it now could waste a task or race the reaper (D16)."""
    _set(dispatcher, updated_at=_ago(dispatcher.MAX_QUEUE_SECONDS + 1))
    with pytest.raises(RuntimeError, match="waited"):
        dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls == [] and dispatcher.sqs.sent == []
    assert _job(dispatcher)["scan_status"]["sast"] == "QUEUED"


def test_the_worker_gets_its_time_box(dispatcher):
    dispatcher.dispatch(_message())
    env = {e["name"]: e["value"] for e in dispatcher.ecs.calls[0]["overrides"]["containerOverrides"][0]["environment"]}
    assert env["SCAN_TIMEOUT_SECONDS"] == "600"


def test_tasks_get_a_public_ip_only_outside_the_private_subnets(dispatcher, monkeypatch):
    dispatcher.dispatch(_message())
    network = dispatcher.ecs.calls[0]["networkConfiguration"]["awsvpcConfiguration"]
    assert network["assignPublicIp"] == "ENABLED" and network["subnets"] == ["subnet-a", "subnet-b"]

    monkeypatch.setattr(dispatcher, "ASSIGN_PUBLIC_IP", "DISABLED")
    dispatcher.jobs.put_item(Item={"job_id": JOB_ID, "status": "QUEUED", "scan_status": {"sast": "QUEUED"},
                                   "task_arns": {}, "started_at": {}})
    dispatcher.dispatch(_message())
    assert dispatcher.ecs.calls[1]["networkConfiguration"]["awsvpcConfiguration"]["assignPublicIp"] == "DISABLED"


def test_tasks_are_tagged_with_their_job_for_tracing(dispatcher):
    dispatcher.dispatch(_message())
    tags = {t["key"]: t["value"] for t in dispatcher.ecs.calls[0]["tags"]}
    assert tags == {"job_id": JOB_ID, "scan_type": "sast"}
