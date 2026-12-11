from __future__ import annotations

from pydantic import BaseModel


class LogEntryOut(BaseModel):
    time: str | None = None
    level: str
    event: str
    logger: str = ""
    detail: str = ""
    raw: str


class LogsOut(BaseModel):
    path: str
    entries: list[LogEntryOut]
    total: int
    truncated: bool
