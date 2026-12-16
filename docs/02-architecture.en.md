> [中文](02-architecture.md) · **English**

# 02 — Architecture

## Shape

```text
┌──────────────────────────────┐        ┌──────────────────────────────────┐
│ apps/desktop (Vue 3 + TS)    │  HTTP  │ services/local-api (FastAPI)     │
│ Pinia store, hash router     │◄──────►│ /api/v1 REST + /api/v1/ws        │
│ Vite dev server (1420)        │   WS   │ serves built SPA in production   │
└──────────────────────────────┘        │                                  │
                                        │  CaptureAgent (asyncio task)     │
                                        │   ├─ psutil process detection    │
                                        │   ├─ log discovery               │
                                        │   ├─ PowerLogTailer              │
                                        │   ├─ PowerLogParser              │
                                        │   └─ Recorder → OBS adapter      │
                                        │                                  │
                                        │  SQLite (WAL) via SQLAlchemy 2   │
                                        └──────────────────────────────────┘
```

One process serves the API and (optionally) the built UI. A Tauri shell wraps
the same SPA for a native window. There is no server-side scheduler: the capture
agent is a supervised asyncio task inside the API process, and every state change
is written to SQLite before a WebSocket notification is published.

## Backend packages

| Path | Responsibility |
| --- | --- |
| `app/core/config.py` | `Settings` (pydantic-settings, `BGS_` prefix), storage paths, OBS and agent settings |
| `app/core/db.py` | Engine factory with WAL/foreign keys/busy timeout, session factory |
| `app/core/logging.py` | structlog + rotating file log, secret redaction |
| `app/core/paths.py` | `StorageLayout`, path containment validation |
| `app/core/security.py` | `SecretStore` protocol, DPAPI implementation, memory store |
| `app/core/events.py` | In-process fan-out to WebSocket clients |
| `app/models/` | SQLAlchemy 2 models for all section-9 tables |
| `app/schemas/` | Pydantic request/response models |
| `app/services/` | Profiles, config, sessions, dashboard, directory statistics, analysis runs |
| `app/agent/` | Capture loop and adapters for process, log and OBS |
| `app/analysis/` | Timeline mapping, event detector, scoring rules, segment generation |
| `app/api/` | Routers, dependencies, WebSocket endpoint |
| `app/container.py` | Composition root: settings → engine → services → agent |
| `app/main.py` | App factory, lifespan, error envelope, SPA hosting |
| `migrations/` | Alembic environment and initial schema |

## Capture flow

1. `CaptureAgent._tick()` polls the process list (`psutil`) every
   `capture_poll_seconds`.
2. When Hearthstone appears for the first time, `rescan()` invalidates the cached
   log folder, because each game launch writes a new timestamped folder.
3. `discover_log_dirs()` ranks candidates (manual override, `BGS_AGENT__LOG_DIR`,
   running process path, known installs, drive scan). The newest folder that
   contains `Power.log` is selected.
4. `PowerLogTailer` reads only bytes after the persisted offset. The first read of
   a new file starts at EOF so old games are not replayed.
5. `PowerLogParser.feed()` emits `ParsedEvent` values with a confidence score.
6. `GAME_STARTED` creates a `game_session` (source `LOG`) and starts the
   recorder. `GAME_ENDED` marks the start of the result animation; recording no
   longer waits for a `LoadingScreen.log` scene unload or for the player to click
   past the result. The recorder stops automatically after
   `capture_post_game_delay_seconds` (default 3 s, configurable 0.5–30 s) so the
   result animation is included. Process exit and log rotation still stop on
   their own paths.
7. On stop, ffprobe metadata is stored on the `recording` row; the session is
   marked `COMPLETED` and the event bus publishes `session.ended`.
8. Each event is inserted into `game_event` and the tailer offset is persisted in
   `log_source_state` so a restart resumes at the right byte.

## Failure handling

- OBS unavailable: recording row becomes `UNAVAILABLE`/`FAILED` with
  `error_message`; the session still ends cleanly.
- Log file disappears or rotates: tailer reports `rotated`; the agent re-resolves
  the source on the next tick.
- Process exits without `GAME_ENDED`: the session stops after a 30 second grace
  period and is recorded as `PROCESS_EXIT`.
- API restart: recovery marks open sessions/recordings `INTERRUPTED` with
  `stop_reason=AGENT_RESTART`; no fake "recording" state survives.
- Database writes are transactional per event; a failed insert is logged and does
  not abort the capture loop.

## Frontend structure

| Path | Responsibility |
| --- | --- |
| `src/api/client.ts` | Fetch wrapper, error envelope, Tauri-aware origin, WS URL |
| `src/api/index.ts` | Typed endpoint modules (`profileApi`, `agentApi`, …) |
| `src/stores/app.ts` | Dashboard state, WebSocket reconnect, toasts, actions |
| `src/views/` | Dashboard, sessions, session detail, recordings, profiles, settings |
| `src/components/` | Status pill, stat card, empty state, page header |
| `src/router.ts` | Hash history so deep links work in Tauri and static hosting |

The UI is read-mostly: it renders server state and calls explicit action
endpoints. It never derives game facts on its own.

## Boundaries and adapters

OBS, game logs, FFmpeg, LLM, TTS and publishing are adapter seams. Only the OBS
and log adapters (plus ffprobe metadata reading and the mock recorder) are
implemented in Phase 0–2. Video rendering and publishing are deliberately absent;
see `06-video-pipeline.md` and `07-publish-adapters.md`.
