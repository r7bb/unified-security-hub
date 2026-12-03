"""Listing projects and targets for the console's pickers. Targets never expose their verification token."""

import logging
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app import store
from app.routers import projects, targets


@pytest.fixture
def tables(monkeypatch):
    with mock_aws():
        ddb: Any = boto3.resource("dynamodb", region_name="us-east-1")  # boto3 ships no types
        jobs = ddb.create_table(TableName="ush_jobs", BillingMode="PAY_PER_REQUEST",
                                KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                                AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}])
        target_table = ddb.create_table(TableName="ush_targets", BillingMode="PAY_PER_REQUEST",
                                        KeySchema=[{"AttributeName": "target_id", "KeyType": "HASH"}],
                                        AttributeDefinitions=[{"AttributeName": "target_id", "AttributeType": "S"}])
        monkeypatch.setattr(store, "jobs", jobs)
        monkeypatch.setattr(store, "targets", target_table)
        monkeypatch.setattr(store, "_list_cache", {})
        yield


def _job(project: str, branch: str) -> None:
    store.new_job(project=project, branch=branch, scan_types=["sast"], requester="rohit", source="dashboard",
                  status="AWAITING_UPLOAD")


def _target(target_id: str, created_at: str, verified: bool) -> None:
    store.put_target({"target_id": target_id, "base_url": f"http://10.20.10.{len(target_id)}:3000",
                      "owner": "allen", "token": f"secret-token-{target_id}", "verified": verified,
                      "created_at": created_at})


def test_projects_list_each_project_once_with_its_branches(tables):
    for project, branch in [("juice", "main"), ("demo", "main"), ("demo", "feature/x"), ("demo", "main")]:
        _job(project, branch)
    assert projects.list_projects() == [
        {"project": "demo", "branches": ["feature/x", "main"]},
        {"project": "juice", "branches": ["main"]},
    ]


def test_projects_are_empty_before_any_scan(tables):
    assert projects.list_projects() == []


def test_projects_read_every_page(tables, monkeypatch):
    monkeypatch.setattr(store, "LIST_PAGE_SIZE", 2)
    for n in range(5):
        _job(f"p{n}", "main")
    assert [p["project"] for p in projects.list_projects()] == ["p0", "p1", "p2", "p3", "p4"]


def test_targets_never_include_the_token(tables):
    _target("t1", "2026-12-01T10:00:00+00:00", verified=True)
    listed = targets.list_targets()
    assert listed and all("token" not in t for t in listed)
    assert "secret-token" not in repr(listed)


def test_targets_are_newest_first_with_their_verified_state(tables):
    _target("old", "2026-12-01T10:00:00+00:00", verified=True)
    _target("new", "2026-12-02T10:00:00+00:00", verified=False)
    listed = targets.list_targets()
    assert [(t["target_id"], t["verified"]) for t in listed] == [("new", False), ("old", True)]
    assert set(listed[0]) == {"target_id", "base_url", "owner", "verified", "created_at"}


def test_a_listing_stops_at_its_page_bound_and_says_so(tables, monkeypatch, caplog):
    monkeypatch.setattr(store, "LIST_PAGE_SIZE", 1)
    monkeypatch.setattr(store, "MAX_LIST_PAGES", 2)
    for n in range(5):
        _target(f"t{n}", f"2026-12-0{n + 1}T10:00:00+00:00", verified=False)
    with caplog.at_level(logging.WARNING, logger="ush.api"):
        listed = targets.list_targets()
    assert len(listed) == 2
    assert "stopped after 2 pages" in caplog.text


def test_a_job_without_a_project_or_branch_is_skipped(tables):
    _job("demo", "main")
    store.jobs.put_item(Item={"job_id": "legacy-1", "project": "old"})
    store.jobs.put_item(Item={"job_id": "legacy-2", "branch": "main"})
    assert projects.list_projects() == [{"project": "demo", "branches": ["main"]}]


def test_a_verified_target_lists_when_it_was_verified(tables):
    _target("t1", "2026-12-01T10:00:00+00:00", verified=False)
    store.mark_target_verified("t1")
    [listed] = targets.list_targets()
    assert listed["verified"] is True and listed["verified_at"]


def test_the_token_is_never_a_listed_field():
    assert "token" not in store.TARGET_LIST_FIELDS


def test_listings_are_cached_until_the_api_writes(tables):
    _target("t1", "2026-12-01T10:00:00+00:00", verified=False)
    assert len(targets.list_targets()) == 1
    store.targets.put_item(Item={"target_id": "outside", "created_at": "2026-12-02T10:00:00+00:00"})
    assert len(targets.list_targets()) == 1, "a second call within the cache window reads no table"
    _target("t2", "2026-12-03T10:00:00+00:00", verified=False)
    assert len(targets.list_targets()) == 3, "registering a target refreshes the listing"
    projects.list_projects()
    _job("fresh", "main")
    assert [p["project"] for p in projects.list_projects()] == ["fresh"]


def test_the_cache_expires(tables, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(store.time, "monotonic", lambda: clock[0])
    targets.list_targets()
    store.targets.put_item(Item={"target_id": "outside", "created_at": "2026-12-02T10:00:00+00:00"})
    clock[0] += store.LIST_CACHE_SECONDS + 1
    assert len(targets.list_targets()) == 1
