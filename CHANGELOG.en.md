> [中文](CHANGELOG.md) · **English**

# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.6.3] - 2026-12-12

### Fixed

- Fixed recording probes failing under `uvicorn --reload`: Windows'
  Selector event loop does not support `asyncio` subprocesses, so recordings
  that were written correctly were marked
  "Recording file is missing or not a playable video".
- `ffprobe` / `ffmpeg` now run through `subprocess.run` in a worker thread,
  independent of the event loop; added a Selector-loop regression test.
  71 backend tests pass.

## [0.6.2] - 2026-12-12

### Fixed

- No longer guesses the result animation length with a fixed delay. After
  `GAME_ENDED`, the agent watches `LoadingScreen.log` for the `GAMEPLAY → BACON`
  scene unload and stops one second after the player leaves the board, keeping
  the final combat animation and placement screen intact.
- `capture_post_game_max_wait_seconds` (default 60 s) is the fallback cap when
  that log is unavailable; the settings field is now "Max recording after game
  end (seconds)".
- Added a scene-unload regression test; 70 backend tests pass.

## [0.6.1] - 2026-12-11

### Fixed

- Recording now continues for a configurable **12 seconds** after game end
  (`capture_post_game_delay_seconds`) instead of 2 seconds, covering the final combat
  animation, victory/defeat sequence and placement result.
- The change applies to new games only; existing recordings cannot be extended.
- The Settings field is now "Keep recording after game end (seconds)" with a hint.

## [0.6.0] - 2026-12-11

### Added

- Video rendering engine: timeline JSON (`1.0` / template `phase4-v1`), full-match and
  highlight shorts, landscape 1920x1080 and portrait 1080x1920, ASS subtitles,
  loudness-normalized audio, and PNG covers.
- Render task queue: idempotency keys, progress, cancellation, failure retry, startup
  recovery, temporary-directory rendering, QC before atomic move into `data/videos`;
  raw recordings stay read-only.
- Quality report: duration, resolution, video/audio streams, file size and frame rate
  checks with `PASS` / `WARN` / `FAIL`.
- `app/video/` modules (timeline, templates, subtitles, cover, ffmpeg, qc, service) and
  `/api/v1/videos/tasks`, `/api/v1/videos/assets` APIs.
- Vue video library: playback, covers, quality status, render progress, retry/cancel;
  generate a full match from a session or a highlight short from an analysis segment.

### Tests

- Added ten-source full-render acceptance, landscape/portrait, subtitles, retry and
  raw-recording hash preservation tests; 70 backend tests pass.

## [0.5.0] - 2026-12-11

### Added

- Event evidence model: `game_event` now stores `evidence_level`,
  `verification_status`, and `raw_reference`; events keep their source,
  confidence, and raw log line number.
- `REWARD_CANDIDATES_SHOWN` is emitted only when the local player is shown
  `BATTLEGROUND_QUEST_REWARD` + `DISCOVER=1` candidates. It carries
  `selection_confirmed=false` and never infers the player's final choice.
- `COMBAT_DAMAGE_SUMMARY` records local hero health/armor deltas inside
  `BACON_IN_COMBAT_PHASE` boundaries. `combat_result=UNKNOWN` and
  `result_confirmed=false`; no per-combat win/loss event is produced.
- Parser upgraded to `power-log/1.4`.

### Changed

- Highlight scoring is weighted by evidence level (DIRECT 1.0 / OBSERVED 0.6 /
  INFERRED 0.3 / UNKNOWN 0); reward candidates and damage summaries are low-weight
  auxiliary signals and cannot form a deterministic segment on their own.
- The analysis timeline shows evidence/verification, reward candidates with
  "selection: unknown", health/armor deltas, and "combat result: unknown".

### Tests

- Added reward-candidate, disappearance-not-selection, multiple-candidate,
  combat start/end, health/armor delta, missing-sample, phase-isolation,
  unconfirmed-scoring, and raw-reference tests; 61 backend tests pass.

## [0.4.0] - 2026-12-11

### Added

- Parse the local hero's `PLAYER_TRIPLES` counter and emit `TRIPLE_CREATED`.
  Validated on 17 real games from 2026-12-11: 41 triples across 16 games.
- Parser upgraded to `power-log/1.3`; triples now flow into the timeline, key
  events, and highlight scoring.

### Fixed

- Terminal `PLAYSTATE` is accepted only on the local hero/player entity, so an
  opponent's or minion's `LOST` can no longer end the match first. When only
  `STATE=COMPLETE` is present, the result is derived from placement: first place
  is `WON`, every other placement is `LOST`.
- Added regression tests for triples, terminal-result ownership, and
  `STATE=COMPLETE` win/loss (53 backend tests).

## [0.3.5] - 2026-12-11

### Fixed

- Replay after a late log attach is now parsed in the same poll instead of
  being discarded and rewound again. Fixes sessions and OBS recording
  starting one to two minutes after the match had already begun.
- Added a regression assertion that the replay tick must create the session,
  not merely reset the tailer offset.

## [0.3.4] - 2026-12-11

### Fixed

- Detect the local player seat from `GameAccountId` instead of hard-coding
  `PlayerID=1`; fixes missing or wrong hero, purchase, and damage events in
  lobbies where the local player is not seat 1.
- A reconnect's new `CREATE_GAME` now starts a "reconnect snapshot". Events
  emitted during the snapshot get lower confidence and are excluded from
  highlight scoring, so the reconnect burst cannot inflate a segment score.
- Parser version raised to `power-log/1.2`; added regression tests for seat
  detection and snapshot marking.

### UI

- The analysis timeline labels "reconnect snapshot" events and explains that
  they are excluded from scoring.

## [0.3.3] - 2026-12-11

### Fixed

- Live-game replay now only accepts `CREATE_GAME` from the GameState stream and
  ignores the duplicate line in the `PowerTaskList` stream. This fixes the agent
  repeatedly rewinding without creating a session or starting OBS after a game
  had already begun.
- Added two regression tests for the duplicate `CREATE_GAME` and task-list-only
  cases.

## [0.3.2] - 2026-12-11

### Added

- Bilingual documentation: `README.md`, `AGENTS.md`, `CHANGELOG.md`, `docs/01`–`docs/10`
  and the ADRs are Chinese-first, with English mirrors in sibling `*.en.md` files and a
  language switch at the top of every page.

### Changed

- Documentation now defaults to Chinese while the English pages keep the original content;
  version bumped to `0.3.2`.

## [0.3.1] - 2026-12-11

### Added

- Centered confirmation dialog for session deletion, with a keyboard trap,
  Escape/backdrop cancel, and an optional "also delete the local recording
  file" checkbox.
- `DELETE /api/v1/sessions/{id}?delete_files=true` removes the finalized
  recording file after an explicit opt-in; the default remains a soft delete
  that keeps files on disk.

### Changed

- Version bumped to `0.3.1` after the delete-dialog polish.

## [0.3.0] - 2026-12-11

### Added

- Diagnostics log page (`#/logs`) backed by `GET /api/v1/logs`; the rolling
  `app.log` is now JSON so entries can be filtered by level and keyword, with
  auto-refresh and raw-line tooltips.
- Soft-delete for bad session records (`DELETE /api/v1/sessions/{id}`) with
  delete controls in the session list and detail views. Raw recordings are
  never removed from disk.
- Regression tests for session deletion and log parsing/filtering; backend
  suite is 44 tests, frontend suite is 6.

### Changed

- Version bumped to `0.3.0` for the diagnostics module.
- Recording metadata now exposes `file_exists`; missing files show a clear
  warning instead of an empty player.

### Fixed

- Windows `ConnectionResetError` shutdown noise from asyncio is ignored by the
  API loop and filtered out of the diagnostics view.

## [0.2.0] - 2026-12-11

### Added

- Conservative parser `power-log/1.1`: purchases (`TB_BaconShop_DragBuy`), sells
  (`TB_BaconShop_DragSell`), shop rerolls, local hero damage, combat end,
  placement/result, and duplicate `PowerTaskList` suppression. Only patterns
  verified against real logs are emitted; the placeholder hero
  `TB_BaconShop_HERO_PH` is ignored.
- Analysis pipeline under `services/local-api/app/analysis/`: recording-time
  timeline mapping, key-event detector, explainable weighted scoring, and
  segment merging/bounds enforcement.
- `analysis_run` table plus timeline/scoring columns on `game_event` and profile
  scoping, segment metadata and statuses on `highlight`.
- Analysis API: session analysis/timeline/highlights, event detail, manual
  re-analysis, run status, scoring rules, and segment start/end/status editing.
- Automatic analysis after a first-place (`result_rank = 1`) game with a
  completed recording; manual re-analysis remains available for every session.
- Vue analysis view (`#/sessions/:id/analysis`) with timeline, key events,
  score, candidate segments, editable ranges and accept/reject.

### Changed

- `game_session` now records `log_path` and `log_start_offset` for new sessions
  so the source log of a session can be audited.
- Session detail links to the analysis view.
- Version bumped to `0.2.0`; major feature modules now bump the minor version.

### Fixed

- A freshly created `Power.log` is no longer attached at EOF after the match
  has started; the agent starts new small logs at offset 0 and rewinds when it
  detects a live `CREATE_GAME`, so OBS recording is not skipped.
- Application logging now starts after migrations, so the rolling log is no
  longer silently discarded by Alembic's logging configuration.

## [0.1.0] - 2026-12-10

Initial implementation of Phase 0, Phase 1 and Phase 2 from the platform plan.

### Added

- **Phase 0 — repository and environment baseline**
  - Monorepo: `apps/desktop` (Vue 3 + TypeScript + Vite + Pinia, Tauri 2 shell)
    and `services/local-api` (FastAPI, SQLAlchemy 2, Alembic).
  - FastAPI on `127.0.0.1:8787` with request IDs, a uniform error envelope,
    CORS for local dev, and SPA hosting of the built UI.
  - SQLite with WAL, foreign keys, busy timeout, a 13-table schema and an
    initial Alembic migration; automatic `upgrade head` at startup.
  - Structured logging with secret redaction; Windows DPAPI secret store.
  - pytest, Vitest, ruff, mypy and ESLint configuration.
  - Windows `setup.ps1`, `check-env.ps1`, `dev-start.ps1`, `dev-stop.ps1`,
    `dev-api.ps1` and a Playwright-based `ui-smoke.py`.
  - Documentation set (`docs/01`–`docs/10`) plus three ADRs and this changelog.

- **Phase 1 — profiles and workbench**
  - Profile CRUD (max 8), case-insensitive unique names, first-profile
    activation, soft delete with active-profile reassignment.
  - Strict per-profile scoping of sessions, recordings, dashboard stats and
    recording file access; cross-profile IDs return 404.
  - `system_config` runtime settings with validation (log directory, capture
    toggles, theme) and a `config.updated` event.
  - Desk dashboard: capture agent state, process/OBS/log-source health,
    storage usage, recent sessions and recordings, warnings.
  - WebSocket `/api/v1/ws` with `ws.ready`, heartbeat pings, reconnect backoff
    in the client, and REST refetch as the source of truth.
  - Vue views for dashboard, sessions (pagination/filter), session detail with
    inline video and event timeline, recordings library, profiles and settings.
  - Chinese-first UI (`vue-i18n`) with a persisted Chinese/English switcher,
    localized dates, durations, statuses and error toasts. Dashboard warnings
    now carry stable codes so the UI can translate them.

- **Phase 2 — detection, capture, recording**
  - Hearthstone process detection via psutil, with a low-confidence
    `PROCESS_FALLBACK` mode when no log source is available.
  - Log discovery driven by the running executable path (Battle.net installs),
    registry/Steam/Program Files fallbacks, a shallow drive scan, and
    per-launch timestamped session folders.
  - Incremental, rotation/truncation-safe `Power.log` tailer with persisted
    offsets in `log_source_state`; first read starts at EOF to avoid replay. If a
    restart lands while a game is still live, the tailer rewinds to that game's
    `CREATE_GAME` line so the session and OBS recording are not lost.
  - Log discovery watches the newest timestamped launch folder even before
    `Power.log` exists (the game creates the folder first), so a game start is
    picked up within one poll instead of waiting for a rescan.
  - Versioned conservative parser (`power-log/1.0`) for game start/end, turns,
    phases, combat, and hero identification with per-event confidence.
  - Session history resolves the local Battlegrounds hero from the
    `HERO_ENTITY` tag plus the hero card entity, storing the client-localized
    hero name (`game_session.hero_name`) alongside the card ID.
  - obs-websocket 5.x client (Hello/Identify auth, correlated requests,
    timeouts, recording start/stop/status), a DPAPI-backed password endpoint
    and an explicit mock adapter that renders playable test videos. Stop polls
    ffprobe until OBS has finished muxing so a still-writing file is not
    recorded as a failed capture.
  - Session ↔ recording linkage (one recording per session), ffprobe metadata,
    delayed stop after game end, log-rotation handling and interrupted-session
    recovery on restart. The log source is frozen for the life of a session so a
    mid-game rescan cannot replay another game into it.

### Verification

- Backend: 28 pytest tests pass; ruff and mypy (53 files) are clean.
- Frontend: 6 Vitest tests pass; vue-tsc, ESLint and the production build pass.
- End-to-end with mock OBS: real `Power.log` discovery/tailing on a live
  Hearthstone install and a synthetic game produced a `LOG` session with six
  parsed events and a playable linked MP4.
- End-to-end with real OBS Studio 5.7.6: password authentication, StartRecord /
  StopRecord and session linkage produced a 2560x1440 60 fps H.264 MKV with
  probed duration and size.
- UI smoke test visited every route with no console or page errors.

### Known limitations

- One short real-OBS recording is verified; the 20-real-game acceptance campaign
  is still pending, so sustained capture quality and disk throughput are not yet
  proven.
- Rust/cargo is absent, so the Tauri shell is scaffolded and configured but was
  not compiled or bundled here.
- Video rendering, highlight detection, titles/thumbnails, LLM commentary, TTS
  and publishing are not implemented. No platform upload, including Bilibili,
  is supported.
- Log discovery assumes the default log layout; a changed Hearthstone build may
  require a manual log directory override.
