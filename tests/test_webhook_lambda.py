"""Webhook Lambda (D18): GitHub PR events reach the pipeline without the API host. Threat T1."""

import base64
import hashlib
import hmac
import io
import json
import zipfile
from http import HTTPStatus
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from lambdas import load_lambda

SECRET = "webhook-secret-for-tests"
SHA = "9fceb02d0ae598e95dc970b74767f19372d61af8"
BUCKET = "ush-artifacts"
ENV = {"JOBS_TABLE": "ush_jobs", "BUCKET": BUCKET, "QUEUE_URL": "", "WEBHOOK_SECRET_PARAM": "/ush/webhook_secret",
       "GITHUB_TOKEN_PARAM": "/ush/github_token", "AWS_LAMBDA_FUNCTION_NAME": "ush_webhook"}
PR = {"action": "opened", "repository": {"full_name": "r7bb/demo"},
      "pull_request": {"number": 7, "head": {"ref": "feat", "sha": SHA}, "base": {"ref": "main"},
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
    assert (job["repo"], job["commit_sha"], job["pr_number"], job["base_branch"]) == ("r7bb/demo", SHA, 7, "main")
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
        assert (repo, sha, token) == ("r7bb/demo", SHA, "gh-token")
        Path(dest).write_bytes(_zip_bytes())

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
        import urllib.error
        from email.message import Message
        raise urllib.error.HTTPError("https://api.github.com/repos/r7bb/demo/zipball/x", 404, "Not Found", Message(),
                                     None)

    monkeypatch.setattr(webhook, "download_zipball", broken_download)
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    report = json.loads(webhook.s3.get_object(Bucket=BUCKET, Key=f"reports/{job['job_id']}/sast.raw.json")["Body"]
                        .read())
    assert report["error"] == "could not fetch source: GitHub answered HTTP 404"
    assert "Messages" not in boto3.client("sqs", region_name="us-east-1").receive_message(QueueUrl=webhook.QUEUE_URL)


def _delivered(body: bytes, delivery: str = "72d3162e-cc78-11e3-81ab-4c9367dc0958", **kwargs) -> dict:
    request = _request(body, **kwargs)
    request["headers"]["X-GitHub-Delivery"] = delivery
    return request


def test_a_replayed_delivery_creates_no_second_job(webhook):
    first = webhook.handler(_delivered(json.dumps(PR).encode()), None)
    again = webhook.handler(_delivered(json.dumps(PR).encode()), None)
    assert first["statusCode"] == 202 and again["statusCode"] == 200
    assert len(_jobs(webhook)) == 1 and len(webhook.lambda_client.invoked) == 1


@pytest.mark.parametrize("change", [
    {"repository": {"full_name": "r7bb/demo/../../other"}},
    {"pull_request": {**PR["pull_request"], "head": {"ref": "feat", "sha": SHA + "/../../x"}}},
])
def test_unexpected_repo_or_commit_values_are_rejected(webhook, change):
    response = webhook.handler(_request(json.dumps({**PR, **change}).encode()), None)
    assert response["statusCode"] == 400 and _jobs(webhook) == []


def test_a_signed_but_malformed_payload_is_a_bad_request(webhook):
    assert webhook.handler(_request(b"not json"), None)["statusCode"] == 400
    assert webhook.handler(_request(b'{"action": "opened"}'), None)["statusCode"] == 400


@pytest.mark.parametrize("login", [None, "", "   "])
def test_a_pull_request_without_an_author_is_a_bad_request(webhook, login):
    pr = {**PR, "pull_request": {**PR["pull_request"], "user": {"login": login}}}
    assert webhook.handler(_request(json.dumps(pr).encode()), None)["statusCode"] == 400
    assert _jobs(webhook) == []


def test_an_alb_request_can_never_take_the_fetch_path(webhook):
    request = _request(b"{}", secret="wrong")
    request["fetch"] = {"job_id": "anything"}
    assert webhook.handler(request, None)["statusCode"] == 401


def test_a_second_fetch_for_the_same_job_does_nothing(webhook, monkeypatch):
    job = _created_job(webhook)
    downloads = []
    monkeypatch.setattr(webhook, "download_zipball",
                        lambda *args: (downloads.append(args), Path(args[3]).write_bytes(_zip_bytes())))
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    assert len(downloads) == 1


def test_a_rejected_archive_reports_a_fixed_reason(webhook, monkeypatch):
    from ush_core.safe_zip import UnsafeArchiveError

    job = _created_job(webhook)

    def evil(*args):
        raise UnsafeArchiveError("member '<script>alert(1)</script>' escapes the target directory")

    monkeypatch.setattr(webhook, "download_zipball", evil)
    webhook.handler({"fetch": {"job_id": job["job_id"]}}, None)
    report = json.loads(webhook.s3.get_object(Bucket=BUCKET, Key=f"reports/{job['job_id']}/sast.raw.json")["Body"]
                        .read())
    assert report["error"] == "could not fetch source: archive rejected"


def test_every_answer_carries_a_status_description_with_a_reason_phrase(webhook):
    """An ALB Lambda target answers 502 unless statusDescription reads like "200 OK"; a bare "200" broke every delivery."""
    answers = {
        401: webhook.handler(_request(json.dumps(PR).encode(), secret="wrong"), None),
        200: webhook.handler(_request(b"{}", event="ping"), None),
        202: webhook.handler(_request(json.dumps(PR).encode()), None),
        400: webhook.handler(_request(json.dumps({"action": "opened"}).encode()), None),
    }
    for code, response in answers.items():
        assert response["statusCode"] == code
        assert response["statusDescription"] == f"{code} {HTTPStatus(code).phrase}"
