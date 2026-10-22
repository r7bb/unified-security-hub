"""One severity scale for every scanner."""

from enum import IntEnum


class Severity(IntEnum):
    INFO = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

    @property
    def blocks_pr(self) -> bool:
        """HIGH and CRITICAL count as high severity for the PR gate."""
        return self >= Severity.HIGH

    @classmethod
    def parse(cls, value: str) -> "Severity":
        return cls[value.strip().upper()]


SEMGREP = {"ERROR": Severity.HIGH, "WARNING": Severity.MEDIUM, "INFO": Severity.LOW}
ZAP_RISKCODE = {"3": Severity.HIGH, "2": Severity.MEDIUM, "1": Severity.LOW, "0": Severity.INFO}
SARIF_LEVEL = {Severity.CRITICAL: "error", Severity.HIGH: "error", Severity.MEDIUM: "warning",
               Severity.LOW: "note", Severity.INFO: "note"}
