"""Processor (D16): finished scans never change, and an error report fails the scan with an alert."""

import json

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

JOB_ID = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
BUCKET = "ush-artifacts"
ENV = {"JOBS_TABLE": "ush_jobs", "FINDINGS_TABLE": "ush_findings", "ALERT_TOPIC_ARN": "arn:aws:sns:topic"}


class FakeSns:
    def __init__(self):
        self.published: list[dict] = []

    def publish(self, **kwargs):
        self.published.append(kwargs)


class FakeGithub:
    def __init__(self):
        self.statuses: list[tuple] = []

    def post_commit_status(self, repo, sha, token, passed, description, target_url=None, context="ush/sast"):
        self.statuses.append((repo, sha, passed, description))


@pytest.fixture
def processor(monkeypatch):
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
        )
        module = load_lambda("processor", ENV, monkeypatch)
        module.sns, module.github_client = FakeSns(), FakeGithub()
        monkeypatch.setattr(module, "github_token", lambda: "token")
        yield module


def _job(processor, state: str, **fields) -> None:
    processor.jobs.put_item(Item={"job_id": JOB_ID, "project": "demo", "branch": "main", "source": "dashboard",
                                  "status": "RUNNING", "scan_status": {"sast": state}, "errors": {}, "results": {},
                                  **fields})


def _error_report(processor) -> str:
    key = f"reports/{JOB_ID}/sast.raw.json"
    processor.s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(
        {"schema": "ush.raw/v1", "job_id": JOB_ID, "scan_type": "sast", "reports": [],
         "error": "task stopped (EssentialContainerExited, exit code 137): OutOfMemoryError"}).encode())
    return key


def _stored(processor) -> dict:
    return processor.jobs.get_item(Key={"job_id": JOB_ID})["Item"]


@pytest.mark.parametrize("state", ["QUEUED", "STARTING", "RUNNING"])
def test_an_error_report_fails_an_unfinished_scan_and_alerts(processor, state):
    _job(processor, state)
    processor.process(BUCKET, _error_report(processor))
    job = _stored(processor)
    assert job["scan_status"]["sast"] == "FAILED"
    assert "OutOfMemoryError" in job["errors"]["sast"]
    assert job["status"] == "FAILED"
    assert len(processor.sns.published) == 1


@pytest.mark.parametrize("state", ["COMPLETED", "FAILED"])
def test_a_late_report_never_changes_a_finished_scan(processor, state):
    _job(processor, state, status=state)
    processor.process(BUCKET, _error_report(processor))
    assert _stored(processor)["scan_status"]["sast"] == state
    assert processor.sns.published == []


def test_a_failed_pull_request_scan_fails_the_github_status(processor):
    _job(processor, "RUNNING", source="github", repo="r7bb/demo", commit_sha="abc123", pr_number=1)
    processor.process(BUCKET, _error_report(processor))
    [(repo, sha, passed, description)] = processor.github_client.statuses
    assert (repo, sha, passed) == ("r7bb/demo", "abc123", False)
    assert description.startswith("scan failed")


def test_a_report_for_a_scan_the_job_never_had_is_ignored(processor):
    _job(processor, "RUNNING")
    key = f"reports/{JOB_ID}/x/sast.raw.json"
    processor.s3.put_object(Bucket=BUCKET, Key=key, Body=b'{"error": "forged"}')
    processor.process(BUCKET, key)
    job = _stored(processor)
    assert job["scan_status"] == {"sast": "RUNNING"} and job["status"] == "RUNNING"


def test_a_broken_alert_still_fails_the_github_status(processor):
    def down(**kwargs):
        raise RuntimeError("SNS unavailable")

    processor.sns.publish = down
    _job(processor, "RUNNING", source="github", repo="r7bb/demo", commit_sha="abc123", pr_number=1)
    processor.process(BUCKET, _error_report(processor))
    assert len(processor.github_client.statuses) == 1
    assert _stored(processor)["status"] == "FAILED"


def test_a_retry_after_a_partial_failure_lets_the_job_status_converge(processor):
    _job(processor, "FAILED", status="RUNNING")
    processor.process(BUCKET, _error_report(processor))
    assert _stored(processor)["status"] == "FAILED"


def test_the_github_status_does_not_leak_the_error_detail(processor):
    _job(processor, "RUNNING", source="github", repo="r7bb/demo", commit_sha="abc123", pr_number=1)
    processor.process(BUCKET, _error_report(processor))
    [(_, _, _, description)] = processor.github_client.statuses
    assert "OutOfMemoryError" not in description
