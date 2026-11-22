"""Scan state rules from D16: every scan ends COMPLETED or FAILED, and we can say why."""

from datetime import datetime, timedelta, timezone

import pytest

from ush_core.jobs import Timeouts, job_outcome, overdue, stop_reason

NOW = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)
LIMITS = Timeouts(scan={"sast": 600, "pentest": 1800}, grace=300, start=600, fetch=900, queue=4500)


def ago(seconds: int) -> str:
    return (NOW - timedelta(seconds=seconds)).isoformat()


@pytest.mark.parametrize("states, outcome", [
    ({"sast": "COMPLETED"}, "COMPLETED"),
    ({"sast": "COMPLETED", "pentest": "FAILED"}, "FAILED"),
    ({"sast": "COMPLETED", "pentest": "RUNNING"}, None),
    ({"sast": "STARTING"}, None),
    ({}, None),
])
def test_job_outcome_waits_for_every_scan(states, outcome):
    assert job_outcome(states) == outcome


def test_stop_reason_for_a_non_zero_exit():
    detail = {"stopCode": "EssentialContainerExited", "stoppedReason": "Essential container in task exited",
              "containers": [{"name": "sast", "exitCode": 1}]}
    assert stop_reason(detail) == "task stopped (EssentialContainerExited, exit code 1): Essential container in task exited"


def test_stop_reason_for_out_of_memory():
    detail = {"stopCode": "EssentialContainerExited", "containers": [{"exitCode": 137, "reason": "OutOfMemoryError"}]}
    assert "exit code 137" in stop_reason(detail)
    assert "OutOfMemoryError" in stop_reason(detail)


def test_stop_reason_for_a_task_that_never_started():
    detail = {"stopCode": "TaskFailedToStart", "stoppedReason": "CannotPullContainerError: image not found",
              "containers": [{"name": "sast"}]}
    assert stop_reason(detail) == "task stopped (TaskFailedToStart): CannotPullContainerError: image not found"


def _job(**fields) -> dict:
    base = {"job_id": "j1", "status": "RUNNING", "scan_status": {}, "started_at": {}, "task_arns": {},
            "created_at": ago(60), "updated_at": ago(60)}
    return {**base, **fields}


def test_a_running_scan_within_its_time_box_is_left_alone():
    job = _job(scan_status={"sast": "RUNNING"}, started_at={"sast": ago(600 + 299)})
    assert overdue(job, NOW, LIMITS) == []


def test_a_running_scan_past_its_time_box_and_grace_is_overdue():
    job = _job(scan_status={"sast": "RUNNING"}, started_at={"sast": ago(600 + 301)}, task_arns={"sast": "arn:t1"})
    [(scan_type, reason, arn)] = overdue(job, NOW, LIMITS)
    assert (scan_type, arn) == ("sast", "arn:t1")
    assert "time box" in reason


def test_each_scan_type_has_its_own_time_box():
    job = _job(scan_status={"pentest": "RUNNING"}, started_at={"pentest": ago(1200)})
    assert overdue(job, NOW, LIMITS) == []


def test_a_scan_stuck_starting_is_overdue_without_a_task_to_stop():
    job = _job(scan_status={"sast": "STARTING"}, started_at={"sast": ago(601)})
    assert overdue(job, NOW, LIMITS) == [("sast", "task did not start within 600 s", None)]


def test_a_job_stuck_fetching_source_is_overdue():
    job = _job(status="FETCHING_SOURCE", scan_status={"sast": "QUEUED"}, created_at=ago(901), updated_at=ago(901))
    assert overdue(job, NOW, LIMITS) == [("sast", "source download did not finish within 900 s", None)]


def test_finished_scans_and_recently_queued_scans_are_not_overdue():
    job = _job(scan_status={"sast": "COMPLETED", "pentest": "QUEUED"}, started_at={"sast": ago(9999)})
    assert overdue(job, NOW, LIMITS) == []


@pytest.mark.parametrize("status", ["QUEUED", "RUNNING"])
def test_a_scan_queued_longer_than_the_queue_limit_is_overdue(status):
    """Found on AWS: a scan whose message died in the dead letter queue stayed QUEUED forever (D16)."""
    job = _job(status=status, scan_status={"sast": "COMPLETED", "pentest": "QUEUED"}, updated_at=ago(4501))
    assert overdue(job, NOW, LIMITS) == [("pentest", "not started within 4500 s of being queued", None)]


@pytest.mark.parametrize("status", ["AWAITING_UPLOAD", "COMPLETED", "FAILED"])
def test_a_job_that_is_not_waiting_for_a_slot_is_never_queue_overdue(status):
    # AWAITING_UPLOAD scans are QUEUED in scan_status but have not been sent to the dispatcher yet.
    job = _job(status=status, scan_status={"sast": "QUEUED"}, updated_at=ago(99999))
    assert overdue(job, NOW, LIMITS) == []


def test_a_scan_without_a_start_time_is_left_alone():
    # Jobs created before started_at existed; nothing reliable to measure.
    assert overdue(_job(scan_status={"sast": "RUNNING"}), NOW, LIMITS) == []


def test_a_new_job_item_has_every_field_the_pipeline_reads():
    from ush_core.jobs import new_job_item

    item = new_job_item(job_id="j1", project="r7bb/demo", branch="feat", scan_types=["sast"], requester="allen",
                        source="github", status="FETCHING_SOURCE", created_at="t0", commit_sha="abc", pr_number=None)
    assert item["project_branch"] == "r7bb/demo#feat"
    assert item["scan_status"] == {"sast": "QUEUED"}
    assert {k: item[k] for k in ("task_arns", "started_at", "results", "errors")} == dict.fromkeys(
        ("task_arns", "started_at", "results", "errors"), {})
    assert item["source_key"] == "uploads/j1/source.zip"
    assert item["commit_sha"] == "abc" and "pr_number" not in item
    assert item["created_at"] == item["updated_at"] == "t0"


def test_the_scan_message_matches_contract_c2():
    from ush_core.jobs import scan_message

    job = {"job_id": "j1", "scan_types": ["sast", "pentest"], "source_key": "uploads/j1/source.zip",
           "target_url": "http://10.20.1.10:3000", "project": "ignored"}
    assert scan_message(job) == {"job_id": "j1", "scan_types": ["sast", "pentest"],
                                 "source_key": "uploads/j1/source.zip", "target_url": "http://10.20.1.10:3000"}


@pytest.mark.parametrize("requester", ["", "   "])
def test_t3_a_job_must_say_who_asked_for_it(requester):
    from ush_core.jobs import new_job_item

    with pytest.raises(ValueError, match="requester"):
        new_job_item(job_id="j1", project="p", branch="main", scan_types=["sast"], requester=requester,
                     source="dashboard", status="AWAITING_UPLOAD", created_at="2026-10-30T12:00:00+00:00")


def test_t3_a_job_must_say_when_it_was_created():
    from ush_core.jobs import new_job_item

    with pytest.raises(ValueError, match="created_at"):
        new_job_item(job_id="j1", project="p", branch="main", scan_types=["sast"], requester="allen",
                     source="dashboard", status="AWAITING_UPLOAD", created_at="")
