"""Data shapes shared across services. See docs/CONTRACTS.md."""

from dataclasses import asdict, dataclass, field
from enum import Enum

from .severity import Severity


class ScanType(str, Enum):
    SAST = "sast"
    PENTEST = "pentest"


class JobStatus(str, Enum):
    AWAITING_UPLOAD = "AWAITING_UPLOAD"
    FETCHING_SOURCE = "FETCHING_SOURCE"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class Finding:
    scan_type: ScanType
    tool: str
    rule_id: str
    severity: Severity
    message: str
    cwe: list[str] = field(default_factory=list)
    # SAST location
    file: str | None = None
    line: int | None = None
    snippet: str | None = None
    # Pentest location
    method: str | None = None
    endpoint: str | None = None
    parameter: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["scan_type"] = self.scan_type.value
        d["severity"] = self.severity.name
        return d
