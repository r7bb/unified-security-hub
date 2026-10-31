"""Suppress maps only a missing finding to 404; other store errors are not hidden."""

import pytest
from botocore.exceptions import ClientError
from fastapi import HTTPException

from app import store
from app.routers import findings
from app.schemas import SuppressRequest


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, "UpdateItem")


class FakeTable:
    def __init__(self, error: Exception | None = None):
        self.error = error

    def update_item(self, **kwargs):
        if self.error:
            raise self.error


def _request() -> SuppressRequest:
    return SuppressRequest(project="demo", branch="main", fingerprint="fp1", reason="test only", requester="rohit")


def test_suppress_returns_suppressed(monkeypatch):
    monkeypatch.setattr(store, "findings", FakeTable())
    assert findings.suppress(_request()) == {"fingerprint": "fp1", "status": "SUPPRESSED"}


def test_suppress_of_a_missing_finding_is_404(monkeypatch):
    monkeypatch.setattr(store, "findings", FakeTable(_client_error("ConditionalCheckFailedException")))
    with pytest.raises(HTTPException) as exc:
        findings.suppress(_request())
    assert exc.value.status_code == 404


def test_suppress_does_not_hide_other_store_errors(monkeypatch):
    monkeypatch.setattr(store, "findings", FakeTable(_client_error("ProvisionedThroughputExceededException")))
    with pytest.raises(ClientError):
        findings.suppress(_request())


@pytest.mark.parametrize("requester", ["", "   ", "\x1f", "\t\n"])
def test_t3_the_api_rejects_a_scan_without_a_requester(requester):
    from pydantic import ValidationError

    from app.schemas import ScanRequest

    with pytest.raises(ValidationError):
        ScanRequest(project="demo", scan_types=["sast"], requester=requester)


@pytest.mark.parametrize("requester", ["", "   ", "\x1f"])
def test_t3_a_suppression_must_say_who_made_it(requester):
    from pydantic import ValidationError

    from app.schemas import SuppressRequest

    with pytest.raises(ValidationError):
        SuppressRequest(project="demo", branch="main", fingerprint="fp1", reason="false positive", requester=requester)
