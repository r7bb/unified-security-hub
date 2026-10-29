"""A3: the smoke script drives the real processor code end to end (moto here, the deployed stack in A3's check)."""

import importlib.util
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

BUCKET = "ush-artifacts"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_processor.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("smoke_processor", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stack(monkeypatch):
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        ddb = boto3.client("dynamodb", region_name="us-east-1")
        ddb.create_table(TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
                         KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}])
        ddb.create_table(TableName="ush_findings", BillingMode="PAY_PER_REQUEST",
                         KeySchema=[{"AttributeName": "project_branch", "KeyType": "HASH"},
                                    {"AttributeName": "fingerprint", "KeyType": "RANGE"}],
                         AttributeDefinitions=[{"AttributeName": "project_branch", "AttributeType": "S"},
                                               {"AttributeName": "fingerprint", "AttributeType": "S"}])
        processor = load_lambda("processor", {"JOBS_TABLE": "ush_jobs", "FINDINGS_TABLE": "ush_findings",
                                              "ALERT_TOPIC_ARN": "arn:aws:sns:topic"}, monkeypatch)
        processor.sns = type("NoSns", (), {"publish": lambda self, **kwargs: None})()
        smoke = _load_script()
        resource: Any = boto3.resource("dynamodb", region_name="us-east-1")  # boto3 ships no types
        clients = {"s3": boto3.client("s3", region_name="us-east-1"), "jobs": resource.Table("ush_jobs"),
                   "findings": resource.Table("ush_findings")}
        yield smoke, processor, clients


def test_two_runs_complete_and_the_second_finds_nothing_new(stack):
    smoke, processor, clients = stack
    counts = smoke.run(clients["s3"], clients["jobs"], clients["findings"], BUCKET, timeout=5,
                       process_report=processor.process, pause=0)
    assert counts[0]["NEW"] == 1
    assert counts[1]["NEW"] == 0 and counts[1]["OPEN"] == 1


def test_a_processor_that_never_finishes_fails_the_smoke_test(stack):
    smoke, _, clients = stack
    with pytest.raises(smoke.SmokeFailure, match="did not finish"):
        smoke.run(clients["s3"], clients["jobs"], clients["findings"], BUCKET, timeout=1,
                  process_report=lambda bucket, key: None, pause=0)


def test_waits_until_the_job_status_has_caught_up_with_the_scan(stack):
    # The processor finishes the scan and the job in two writes; a poll between them must keep waiting.
    smoke, _, clients = stack
    clients["jobs"].put_item(Item={"job_id": "j1", "status": "RUNNING", "scan_status": {"sast": "COMPLETED"}})
    with pytest.raises(smoke.SmokeFailure, match="did not finish"):
        smoke.wait_for_scan(clients["jobs"], "j1", timeout=1)
