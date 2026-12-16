from __future__ import annotations

from pydantic import BaseModel, Field


class BrowseEntryOut(BaseModel):
    name: str
    path: str
    size: int | None = None


class BrowseOut(BaseModel):
    path: str
    parent: str | None = None
    directories: list[BrowseEntryOut] = Field(default_factory=list)
    files: list[BrowseEntryOut] = Field(default_factory=list)


class DriveOut(BaseModel):
    name: str
    path: str
    label: str = ""
    kind: str = "unknown"


class DrivesOut(BaseModel):
    drives: list[DriveOut] = Field(default_factory=list)
