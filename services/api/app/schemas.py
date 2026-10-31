"""Request bodies for the C6 routes. The dashboard client mirrors these fields."""

from typing import Literal

from pydantic import BaseModel, Field

ScanTypeName = Literal["sast", "pentest"]


class ScanRequest(BaseModel):
    project: str = Field(min_length=1, max_length=100, pattern=r"^[\w.\-/]+$")
    branch: str = Field(default="main", min_length=1, max_length=200)
    scan_types: list[ScanTypeName] = Field(min_length=1)
    target_id: str | None = None
    requester: str = Field(min_length=1, max_length=200, pattern=r"\S")  # who asked, for the audit trail (T3)


class TargetRequest(BaseModel):
    base_url: str
    owner: str = Field(min_length=1, max_length=200)


class SuppressRequest(BaseModel):
    project: str
    branch: str
    fingerprint: str
    reason: str = Field(min_length=5, max_length=500)
    requester: str
