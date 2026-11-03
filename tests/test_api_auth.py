"""API key check (D6) and the route table that applies it. Threat T1, spoofing an API caller."""

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from app import deps
from app.config import settings
from app.main import app

KEY = "k3y-for-tests"


@pytest.fixture
def ssm_key(monkeypatch):
    monkeypatch.setattr(settings, "api_key_param", "/ush/api_key")
    monkeypatch.setattr(settings, "api_key", "")
    monkeypatch.setattr(deps, "secret", lambda name: KEY if name == "/ush/api_key" else "")


def _status(header: str | None) -> int:
    try:
        deps.require_api_key(header)
    except HTTPException as exc:
        return exc.status_code
    return 200


def test_accepts_the_key_from_ssm(ssm_key):
    assert _status(KEY) == 200


@pytest.mark.parametrize("header", [None, "", "wrong", KEY + "x", KEY[:-1], "kéy"])
def test_rejects_a_missing_or_wrong_key(ssm_key, header):
    assert _status(header) == 401


def test_fails_closed_when_no_key_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "api_key_param", "")
    monkeypatch.setattr(settings, "api_key", "")
    assert _status(None) == 503
    assert _status("anything") == 503


def test_fails_closed_when_the_ssm_value_is_empty(monkeypatch):
    monkeypatch.setattr(settings, "api_key_param", "/ush/api_key")
    monkeypatch.setattr(deps, "secret", lambda name: "")
    assert _status("anything") == 503


def test_local_run_uses_the_api_key_env_value(monkeypatch):
    monkeypatch.setattr(settings, "api_key_param", "")
    monkeypatch.setattr(settings, "api_key", KEY)
    assert _status(KEY) == 200
    assert _status("wrong") == 401


def test_ssm_key_wins_over_the_local_value(ssm_key, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "local-only")
    assert _status("local-only") == 401
    assert _status(KEY) == 200


def _uses_api_key(route: APIRoute) -> bool:
    return any(dep.call is deps.require_api_key for dep in route.dependant.dependencies)


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _routes() -> dict[str, APIRoute]:
    return {f"{','.join(sorted(r.methods))} {r.path}": r for r in app.routes if isinstance(r, APIRoute)}


def test_every_api_route_requires_the_key():
    api_routes = {name: r for name, r in _routes().items() if _is_api_path(r.path)}
    assert api_routes, "no /api routes found"
    assert [name for name, r in api_routes.items() if not _uses_api_key(r)] == []


def test_nothing_else_is_mounted_under_api():
    # Mounts, sub apps and websockets would skip the dependency check above.
    paths = [getattr(r, "path", "") for r in app.routes if not isinstance(r, APIRoute)]
    others = [p for p in paths if _is_api_path(p)]
    assert others == []


def test_health_does_not_use_the_api_key():
    assert not _uses_api_key(_routes()["GET /health"])


def test_the_api_no_longer_serves_the_github_webhook():
    # D18: the webhook Lambda behind the ALB handles /webhooks/*, so PR gating survives an API outage.
    assert not [name for name in _routes() if "/webhooks/" in name]
