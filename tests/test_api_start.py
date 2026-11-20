"""Starting a dashboard scan: the uploaded zip is checked before the job is queued, and nothing else starts it."""

import io
import json
import zipfile
from typing import Any

import boto3
import pytest
from fastapi import HTTPException
from moto import mock_aws

from app import store
from app.routers import scans

BUCKET = "ush-artifacts"


def _zip(name: str = "app.py") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(name, "print('scanned, never run')\n")
    return buf.getvalue()


@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        sqs = boto3.client("sqs", region_name="us-east-1")
        queue_url = sqs.create_queue(QueueName="ush_scan_queue")["QueueUrl"]
        ddb: Any = boto3.resource("dynamodb", region_name="us-east-1")  # boto3 ships no types
        jobs = ddb.create_table(TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
                                KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                                AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}])
        monkeypatch.setattr(store, "_s3", s3)
        monkeypatch.setattr(store, "_sqs", sqs)
        monkeypatch.setattr(store, "jobs", jobs)
        monkeypatch.setattr(store.settings, "bucket", BUCKET)
        monkeypatch.setattr(store.settings, "queue_url", queue_url)
        yield s3, sqs, queue_url


def _status(job_id: str) -> str:
    job = store.get_job(job_id)
    assert job is not None
    return job["status"]


def _awaiting_job() -> dict:
    return store.new_job(project="demo", branch="main", scan_types=["sast"], requester="rohit", source="dashboard",
                         status="AWAITING_UPLOAD")


def test_start_queues_a_job_whose_zip_was_uploaded(aws):
    s3, sqs, queue_url = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip())

    assert scans.start_scan(job["job_id"]) == {"job_id": job["job_id"], "status": "QUEUED"}

    assert _status(job["job_id"]) == "QUEUED"
    message = json.loads(sqs.receive_message(QueueUrl=queue_url)["Messages"][0]["Body"])
    assert message["job_id"] == job["job_id"] and message["source_key"] == job["source_key"]


def test_start_before_the_upload_is_a_400_and_queues_nothing(aws):
    _, sqs, queue_url = aws
    job = _awaiting_job()

    with pytest.raises(HTTPException) as exc:
        scans.start_scan(job["job_id"])

    assert exc.value.status_code == 400 and "not been uploaded" in exc.value.detail
    assert _status(job["job_id"]) == "AWAITING_UPLOAD"
    assert "Messages" not in sqs.receive_message(QueueUrl=queue_url)


def test_a_hostile_zip_fails_the_job_and_queues_nothing(aws):
    s3, sqs, queue_url = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip("../escape.py"))

    with pytest.raises(HTTPException) as exc:
        scans.start_scan(job["job_id"])

    assert exc.value.status_code == 400 and "rejected archive" in exc.value.detail
    assert _status(job["job_id"]) == "FAILED"
    assert "Messages" not in sqs.receive_message(QueueUrl=queue_url)


def test_a_job_can_only_be_started_once(aws):
    s3, _, _ = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip())
    scans.start_scan(job["job_id"])

    with pytest.raises(HTTPException) as exc:
        scans.start_scan(job["job_id"])

    assert exc.value.status_code == 409


def test_an_unknown_job_is_a_404(aws):
    with pytest.raises(HTTPException) as exc:
        scans.start_scan("00000000-0000-0000-0000-000000000000")
    assert exc.value.status_code == 404


def test_other_storage_errors_are_not_reported_as_a_missing_upload(aws, monkeypatch):
    """Only a missing object means "not uploaded"; access denied or throttling must surface as a server error."""
    from botocore.exceptions import ClientError

    job = _awaiting_job()

    def denied(**_kwargs):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "denied"}}, "GetObject")

    monkeypatch.setattr(store._s3, "get_object", denied)
    with pytest.raises(ClientError):
        scans.start_scan(job["job_id"])
