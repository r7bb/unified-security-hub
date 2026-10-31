"""Target registration honours the D13 allowlist: our private subnets, nothing else private."""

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


def test_the_allowlist_comes_from_the_environment_and_is_checked(monkeypatch):
    import importlib

    from app import config

    monkeypatch.setenv("PENTEST_ALLOWED_NETWORKS", "10.20.10.0/24, 10.20.11.0/24")
    assert [str(n) for n in importlib.reload(config).Settings().pentest_allowed_networks] == ["10.20.10.0/24",
                                                                                              "10.20.11.0/24"]
    monkeypatch.setenv("PENTEST_ALLOWED_NETWORKS", "0.0.0.0/0")
    with pytest.raises(ValueError):
        importlib.reload(config)
    monkeypatch.delenv("PENTEST_ALLOWED_NETWORKS")
    importlib.reload(config)
