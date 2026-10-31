"""Target registration honours the D13 allowlist: our private subnets, nothing else private."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

from app import store
from app.config import settings
from app.routers import targets
from app.schemas import TargetRequest
from ush_core.targets import parse_allowed_networks


@pytest.fixture
def saved(monkeypatch):
    items: list[dict] = []
    monkeypatch.setattr(store, "put_target", items.append)
    monkeypatch.setattr(settings, "allow_private_targets", False)
    return items


def test_a_private_target_in_the_allowlist_can_be_registered(saved, monkeypatch):
    monkeypatch.setattr(settings, "pentest_allowed_networks", parse_allowed_networks("10.20.10.0/24"))
    reply = targets.register_target(TargetRequest(base_url="http://10.20.10.5:3000", owner="allen"))
    assert reply["base_url"] == "http://10.20.10.5:3000" and saved[0]["verified"] is False


def test_without_the_allowlist_a_private_target_is_refused(saved, monkeypatch):
    monkeypatch.setattr(settings, "pentest_allowed_networks", ())
    with pytest.raises(HTTPException) as exc:
        targets.register_target(TargetRequest(base_url="http://10.20.10.5:3000", owner="allen"))
    assert exc.value.status_code == 400 and saved == []


def _start_api_config(value: str) -> subprocess.CompletedProcess:
    """Import app.config in a fresh interpreter, as the API does at startup, so nothing leaks into other tests."""
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PENTEST_ALLOWED_NETWORKS": value,
           "PYTHONPATH": os.pathsep.join([str(root / "core"), str(root / "services" / "api")])}
    code = "from app.config import settings; print(','.join(str(n) for n in settings.pentest_allowed_networks))"
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)


def test_the_allowlist_comes_from_the_environment():
    started = _start_api_config("10.20.10.0/24, 10.20.11.0/24")
    assert started.returncode == 0 and started.stdout.strip() == "10.20.10.0/24,10.20.11.0/24"


def test_an_unsafe_allowlist_stops_the_api_at_startup():
    started = _start_api_config("0.0.0.0/0")
    assert started.returncode != 0 and "not inside a private range" in started.stderr


def test_verification_failures_do_not_reveal_what_is_listening(monkeypatch):
    # The error text would otherwise tell an API key holder which internal ports are open (refused, timed out...).
    monkeypatch.setattr(settings, "allow_private_targets", True)
    monkeypatch.setattr(store, "get_target", lambda target_id: {"target_id": target_id, "token": "t",
                                                                 "base_url": "http://127.0.0.1:9"})
    with pytest.raises(HTTPException) as exc:
        targets.verify_target("t1")
    assert exc.value.status_code == 400 and exc.value.detail == "could not fetch the verification file"
