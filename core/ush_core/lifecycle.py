"""Finding lifecycle and the PR gate.

States: NEW, OPEN, FIXED, REGRESSED, SUPPRESSED.
Baseline: the latest state for the same project and branch. A PR branch with
no history falls back to its base branch, so existing debt does not fail a
brand new PR (see docs/DECISIONS.md, D3).
"""

from dataclasses import dataclass, field
from enum import Enum

from .models import Finding


class Status(str, Enum):
    NEW = "NEW"
    OPEN = "OPEN"
    FIXED = "FIXED"
    REGRESSED = "REGRESSED"
    SUPPRESSED = "SUPPRESSED"


def diff(previous: dict[str, Status], current: set[str]) -> dict[str, Status]:
    """Return the new status for every fingerprint seen before or now."""
    result: dict[str, Status] = {}
    for fp in current:
        prev = previous.get(fp)
        if prev is None:
            result[fp] = Status.NEW
        elif prev == Status.SUPPRESSED:
            result[fp] = Status.SUPPRESSED
        elif prev == Status.FIXED:
            result[fp] = Status.REGRESSED
        else:
            result[fp] = Status.OPEN
    for fp, prev in previous.items():
        if fp in current:
            continue
        result[fp] = prev if prev in (Status.FIXED, Status.SUPPRESSED) else Status.FIXED
    return result


@dataclass
class GateResult:
    passed: bool
    blocking: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if self.passed:
            return "No new high severity findings"
        return f"{len(self.blocking)} new high severity finding(s)"


def evaluate_gate(findings: dict[str, Finding], statuses: dict[str, Status]) -> GateResult:
    """Fail only when a high severity finding is NEW or REGRESSED in this scan (D2)."""
    blocking = sorted(
        fp for fp, f in findings.items()
        if f.severity.blocks_pr and statuses.get(fp) in (Status.NEW, Status.REGRESSED)
    )
    return GateResult(passed=not blocking, blocking=blocking)
