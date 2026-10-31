"""Request bodies for the C6 routes. The dashboard client mirrors these fields."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field


def _not_blank(value: str) -> str:
    # str.strip(), the same test ush_core.jobs.new_job_item uses, so the two can never disagree.
    if not value.strip():
        raise ValueError("must not be blank")
    return value


# Who asked, for the audit trail (threat model T3).
Requester = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)]

ScanTypeName = Literal["sast", "pentest"]


class ScanRequest(BaseModel):
    project: str = Field(min_length=1, max_length=100, pattern=r"^[\w.\-/]+$")
    branch: str = Field(default="main", min_length=1, max_length=200)
    scan_types: list[ScanTypeName] = Field(min_length=1)
    target_id: str | None = None
    requester: Requester


class TargetRequest(BaseModel):
    base_url: str
    owner: str = Field(min_length=1, max_length=200)


class SuppressRequest(BaseModel):
    project: str
    branch: str
    fingerprint: str
    reason: str = Field(min_length=5, max_length=500)
    requester: Requester
