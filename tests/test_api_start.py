"""Starting a dashboard scan: the upload must exist, then the job is queued at once (D27).

The SAST worker checks the archive (`safe_extract_or_clean`), so start does not download it.
"""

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


def test_start_does_not_download_the_zip(aws, monkeypatch):
    """Downloading and checking every zip in the request is what made a burst of starts slow (A8, D25)."""
    s3, _, _ = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip("../escape.py"))

    def no_download(**_kwargs):
        raise AssertionError("start must not download the source zip")

    monkeypatch.setattr(store._s3, "get_object", no_download)
    monkeypatch.setattr(store._s3, "download_file", no_download)
    assert scans.start_scan(job["job_id"])["status"] == "QUEUED"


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
        raise ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")

    monkeypatch.setattr(store._s3, "head_object", denied)
    with pytest.raises(ClientError):
        scans.start_scan(job["job_id"])


def test_a_start_that_loses_the_race_is_a_409_and_sends_nothing(aws):
    """Two starts can both read AWAITING_UPLOAD; only the one that claims the job may queue it."""
    s3, sqs, queue_url = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip())
    store.claim_start(job["job_id"])  # the other start won between our read and our claim

    with pytest.raises(store.JobNotAwaiting):
        store.start_job(job)

    assert "Messages" not in sqs.receive_message(QueueUrl=queue_url)


def test_a_failed_send_gives_the_job_back_so_start_can_be_retried(aws, monkeypatch):
    s3, _, _ = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip())

    def queue_down(**_kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(store._sqs, "send_message", queue_down)
    with pytest.raises(RuntimeError):
        scans.start_scan(job["job_id"])
    assert _status(job["job_id"]) == "AWAITING_UPLOAD"


def test_a_failed_give_back_does_not_hide_the_send_error(aws, monkeypatch):
    """The reaper ends a scan left QUEUED past the queue limit (A7), so the send error is what the caller needs."""
    s3, _, _ = aws
    job = _awaiting_job()
    s3.put_object(Bucket=BUCKET, Key=job["source_key"], Body=_zip())

    def queue_down(**_kwargs):
        raise RuntimeError("queue unavailable")

    real_move = store._move_status

    def table_down(job_id, before, after):
        if after == "AWAITING_UPLOAD":
            raise ConnectionError("table unavailable")
        real_move(job_id, before, after)

    monkeypatch.setattr(store._sqs, "send_message", queue_down)
    monkeypatch.setattr(store, "_move_status", table_down)
    with pytest.raises(RuntimeError, match="queue unavailable"):
        scans.start_scan(job["job_id"])
