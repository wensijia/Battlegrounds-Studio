> [中文](01-product-requirements.md) · **English**

# 01 — Product Requirements

## Product

Battlegrounds Studio is a Windows-first, local-first desktop application for
Hearthstone Battlegrounds players who want their games captured automatically,
reviewed with an event timeline, and later turned into short-form videos.

The application is a **capture and review tool** in its current form. It does
not play the game, does not inject into it, and does not publish anything
without a human decision.

## Target user

- Plays Hearthstone Battlegrounds on Windows 11.
- Runs OBS Studio locally (or accepts mock recordings while evaluating).
- Wants a searchable library of games without editing video by hand.
- Cares about privacy: game data and recordings stay on the machine.

## Problems solved (Phase 0–2)

1. Starting OBS, remembering to record, and naming files manually is tedious.
2. Game results and heroes are not linked to the resulting video file.
3. Logs are hard to read; a session timeline makes review possible.
4. Multiple players sharing one PC need separate libraries.

## Scope delivered

| Area | Delivered |
| --- | --- |
| Local workspace | FastAPI on `127.0.0.1:8787`, SQLite database, local folders |
| Profiles | Create/rename/activate/soft-delete up to 8 profiles, per-profile isolation |
| Capture agent | Detects the Hearthstone process, discovers `Power.log`, tails incrementally |
| Parser | Passive line parser for game start/end, turns, phases, combat, hero |
| OBS adapter | obs-websocket 5.x client, recording start/stop, status, error handling |
| Mock recorder | Explicit `BGS_OBS__MODE=mock` mode producing playable test videos |
| Session linkage | One session per game, one recording per session, event timeline |
| Recovery | Interrupted sessions/recordings marked `INTERRUPTED` on restart |
| Desktop UI | Dashboard, sessions, session detail, recordings, profiles, settings |
| Operations | Setup, environment check, start/stop scripts; migrations on startup |

## Explicit non-goals (current release)

- No game memory reading, code injection, hooking, or input automation.
- No automatic publishing. Publishing requires a human approval record.
- No Bilibili upload support. The adapter interface exists only as a future
  seam; do not describe Bilibili as supported.
- No LLM commentary, TTS, highlight rendering, or thumbnail generation yet.
- No cloud sync and no telemetry.

## Acceptance criteria

Phase 0:

- UI and API start on Windows 11 with one command.
- `GET /api/v1/health` reports database connectivity.
- Alembic migrates an empty database automatically at startup.
- Backend and frontend test suites pass.

Phase 1:

- Three profiles can coexist; sessions and recordings never leak between them.
- Profile selection and settings survive an application restart.

Phase 2:

- With Hearthstone running, the agent finds the current log folder and reads
  new `Power.log` lines without replaying old games.
- Starting a game creates a session; ending it stops the recording and stores
  duration, size, codec, resolution and fps.
- With logs unavailable and fallback enabled, a low-confidence
  `PROCESS_FALLBACK` session records anyway.
- After a crash, open sessions are marked interrupted instead of staying live.

## Success metrics

- Zero manual steps between launching a game and having a linked recording.
- No orphan recordings: every completed recording belongs to a session.
- No cross-profile data in API responses.
- Restart never leaves a session in `RECORDING` state forever.
