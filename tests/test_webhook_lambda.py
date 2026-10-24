"""Webhook Lambda (D18): GitHub PR events reach the pipeline without the API host. Threat T1."""

import base64
import hashlib
import hmac
import io
import json
import zipfile

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

SECRET = "webhook-secret-for-tests"
BUCKET = "ush-artifacts"
ENV = {"JOBS_TABLE": "ush_jobs", "BUCKET": BUCKET, "QUEUE_URL": "", "WEBHOOK_SECRET_PARAM": "/ush/webhook_secret",
       "GITHUB_TOKEN_PARAM": "/ush/github_token", "AWS_LAMBDA_FUNCTION_NAME": "ush_webhook"}
PR = {"action": "opened", "repository": {"full_name": "r7bb/demo"},
      "pull_request": {"number": 7, "head": {"ref": "feat", "sha": "abc123"}, "base": {"ref": "main"},
                       "user": {"login": "allen"}}}


class FakeLambda:
    def __init__(self):
        self.invoked: list[dict] = []

    def invoke(self, **kwargs):
        self.invoked.append(kwargs)


@pytest.fixture
def webhook(monkeypatch):
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        queue = boto3.client("sqs", region_name="us-east-1").create_queue(QueueName="ush_scan_queue")["QueueUrl"]
        ssm = boto3.client("ssm", region_name="us-east-1")
        ssm.put_parameter(Name="/ush/webhook_secret", Value=SECRET, Type="SecureString")
        ssm.put_parameter(Name="/ush/github_token", Value="gh-token", Type="SecureString")
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
        )
        module = load_lambda("webhook", {**ENV, "QUEUE_URL": queue}, monkeypatch)
        module.lambda_client = FakeLambda()
        yield module


def _request(body: bytes, event: str = "pull_request", secret: str = SECRET, b64: bool = False) -> dict:
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"requestContext": {"elb": {"targetGroupArn": "arn:tg"}}, "httpMethod": "POST",
            "path": "/webhooks/github", "isBase64Encoded": b64,
            "headers": {"X-GitHub-Event": event, "X-Hub-Signature-256": signature, "content-type": "application/json"},
            "body": base64.b64encode(body).decode() if b64 else body.decode()}


def _jobs(webhook) -> list[dict]:
    return webhook.jobs.scan()["Items"]


def test_a_bad_signature_is_rejected_and_creates_nothing(webhook):
    response = webhook.handler(_request(json.dumps(PR).encode(), secret="wrong"), None)
    assert response["statusCode"] == 401
    assert _jobs(webhook) == [] and webhook.lambda_client.invoked == []


def test_ping_and_other_events_are_acknowledged(webhook):
    assert webhook.handler(_request(b"{}", event="ping"), None)["statusCode"] == 200
    assert webhook.handler(_request(b"{}", event="push"), None)["statusCode"] == 200
    assert _jobs(webhook) == []


def test_a_closed_pull_request_is_ignored(webhook):
    response = webhook.handler(_request(json.dumps({**PR, "action": "closed"}).encode()), None)
    assert response["statusCode"] == 200 and _jobs(webhook) == []


@pytest.mark.parametrize("b64", [False, True])
def test_an_opened_pull_request_creates_a_job_and_fetches_later(webhook, b64):
    response = webhook.handler(_request(json.dumps(PR).encode(), b64=b64), None)
    assert response["statusCode"] == 202
    job_id = json.loads(response["body"])["job_id"]
    [job] = _jobs(webhook)
    assert job["job_id"] == job_id and job["status"] == "FETCHING_SOURCE"
    assert (job["repo"], job["commit_sha"], job["pr_number"], job["base_branch"]) == ("r7bb/demo", "abc123", 7, "main")
    [call] = webhook.lambda_client.invoked
    assert call["InvocationType"] == "Event" and call["FunctionName"] == "ush_webhook"
    assert json.loads(call["Payload"]) == {"fetch": {"job_id": job_id}}


def _created_job(webhook) -> dict:
    webhook.handler(_request(json.dumps(PR).encode()), None)
    return _jobs(webhook)[0]


def _zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("demo/app.py", "print('hello')\n")
    return buf.getvalue()


def test_fetch_uploads_the_source_and_queues_the_scan(webhook, monkeypatch):
    job = _created_job(webhook)

    def fake_download(repo, sha, token, dest, max_bytes):
        assert (repo, sha, token) == ("r7bb/demo", "abc123", "gh-token")
        open(dest, "wb").write(_zip_bytes())

    monkeypatch.setattr(webhook, "download_zipball", fake_download)
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    assert webhook.s3.get_object(Bucket=BUCKET, Key=job["source_key"])["Body"].read() == _zip_bytes()
    [message] = boto3.client("sqs", region_name="us-east-1").receive_message(QueueUrl=webhook.QUEUE_URL)["Messages"]
    assert json.loads(message["Body"]) == {"job_id": job["job_id"], "scan_types": ["sast"],
                                           "source_key": job["source_key"]}
    assert _jobs(webhook)[0]["status"] == "QUEUED"


def test_a_failed_fetch_writes_an_error_report_so_the_pr_gets_a_status(webhook, monkeypatch):
    job = _created_job(webhook)

    def broken_download(*args):
        raise OSError("GitHub returned 404")

    monkeypatch.setattr(webhook, "download_zipball", broken_download)
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    report = json.loads(webhook.s3.get_object(Bucket=BUCKET, Key=f"reports/{job['job_id']}/sast.raw.json")["Body"]
                        .read())
    assert "could not fetch source" in report["error"] and "404" in report["error"]
    assert "Messages" not in boto3.client("sqs", region_name="us-east-1").receive_message(QueueUrl=webhook.QUEUE_URL)
