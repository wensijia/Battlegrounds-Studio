> [中文](0001-sync-sqlalchemy.md) · **English**

# ADR 0001 — Synchronous SQLAlchemy with short-lived sessions

- Status: accepted
- Date: 2026-12-10
- Deciders: implementation

## Context

The local API serves one user on one machine with a SQLite database. The capture
agent runs as an asyncio task and writes a handful of rows per second at most.
SQLAlchemy 2 supports both sync and async engines; async adds `aiosqlite`, async
session plumbing, and greenlet-related debugging for every service and test.

## Decision

Use synchronous SQLAlchemy 2 sessions, created per operation from a shared
`sessionmaker`, with `expire_on_commit=False` and `autoflush=False`. The API's
sync route handlers run in FastAPI's thread pool. The capture agent calls the
same service layer; blocking DB calls are short and isolated. Engine pragmas
(WAL, foreign keys, busy timeout) are set on every connection.

## Consequences

- Simpler services, tests and Alembic integration; no greenlet surprises.
- SQLite writes are serialized; fine for one local user.
- Any future long-running DB work inside an asyncio coroutine must be pushed to a
  thread (`asyncio.to_thread`) or moved to a worker process.
- The WebSocket handler is async but never touches the DB directly; it reads the
  in-memory event bus.
