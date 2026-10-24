from typing import Any

from ush_core.fingerprint import fingerprint, normalize_endpoint
from ush_core.models import Finding, ScanType
from ush_core.severity import Severity


def sast(**kw):
    base: dict[str, Any] = dict(scan_type=ScanType.SAST, tool="semgrep", rule_id="sqli", severity=Severity.HIGH,
                                 message="m", file="routes/users.js", line=42, snippet="db.query('x' + id)")
    base.update(kw)
    return Finding(**base)


def pentest(**kw):
    base: dict[str, Any] = dict(scan_type=ScanType.PENTEST, tool="zap", rule_id="zap.40018", severity=Severity.HIGH,
                                 message="m", method="GET", endpoint="/users/42", parameter="id")
    base.update(kw)
    return Finding(**base)


def test_sast_stable_when_line_moves():
    assert fingerprint(sast()) == fingerprint(sast(line=90))


def test_sast_stable_with_whitespace_and_path_prefix():
    assert fingerprint(sast()) == fingerprint(sast(snippet="db.query('x'   +\n id)", file="./routes/users.js"))


def test_sast_changes_with_code():
    assert fingerprint(sast()) != fingerprint(sast(snippet="db.query(sql, [id])"))


def test_pentest_ids_collapse():
    assert fingerprint(pentest()) == fingerprint(pentest(endpoint="/users/7?x=1", method="get"))


def test_pentest_parameter_matters():
    assert fingerprint(pentest()) != fingerprint(pentest(parameter="name"))


def test_normalize_endpoint_placeholders():
    for ep in ["/users/:id", "/users/{id}", "/users/<int:id>", "/users/42/",
               "/users/3f2b8c1e-1a2b-4c3d-9e8f-0a1b2c3d4e5f"]:
        assert normalize_endpoint(ep) == "/users/{id}"
