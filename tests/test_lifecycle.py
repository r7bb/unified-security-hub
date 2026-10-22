from ush_core.lifecycle import Status, diff, evaluate_gate
from ush_core.models import Finding, ScanType
from ush_core.severity import Severity


def f(sev):
    return Finding(scan_type=ScanType.SAST, tool="t", rule_id="r", severity=sev, message="m")


def test_first_scan_all_new():
    assert diff({}, {"a", "b"}) == {"a": Status.NEW, "b": Status.NEW}


def test_full_lifecycle():
    prev = {"open": Status.NEW, "gone": Status.OPEN, "back": Status.FIXED,
            "quiet": Status.SUPPRESSED, "old_fix": Status.FIXED}
    out = diff(prev, {"open", "back", "quiet"})
    assert out["open"] == Status.OPEN
    assert out["gone"] == Status.FIXED
    assert out["back"] == Status.REGRESSED
    assert out["quiet"] == Status.SUPPRESSED
    assert out["old_fix"] == Status.FIXED


def test_unchanged_code_gives_zero_new():
    """Success metric: zero new findings on unchanged code."""
    first = diff({}, {"a", "b"})
    second = diff(first, {"a", "b"})
    assert Status.NEW not in second.values()


def test_gate_blocks_only_new_high():
    findings = {"h_new": f(Severity.HIGH), "h_open": f(Severity.HIGH),
                "m_new": f(Severity.MEDIUM), "c_reg": f(Severity.CRITICAL)}
    statuses = {"h_new": Status.NEW, "h_open": Status.OPEN,
                "m_new": Status.NEW, "c_reg": Status.REGRESSED}
    result = evaluate_gate(findings, statuses)
    assert not result.passed
    assert result.blocking == ["c_reg", "h_new"]


def test_gate_passes_with_suppressed_high():
    assert evaluate_gate({"x": f(Severity.HIGH)}, {"x": Status.SUPPRESSED}).passed
