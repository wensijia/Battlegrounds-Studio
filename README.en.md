> [中文](README.md) · **English**

# Battlegrounds Studio

Windows-first, local-first workspace for Hearthstone Battlegrounds: it detects
the game, records the match through OBS, reads `Power.log` passively, and links
the game timeline to the recording. Everything stays on your machine.

![Dashboard](docs/images/dashboard.png)

## What works today

- **Capture agent** — detects `Hearthstone.exe`, discovers the current timestamped
  log folder, tails `Power.log` incrementally, and starts/stops OBS automatically.
- **Session library** — one session per game with source, confidence, result,
  hero, recording status and an event timeline.
- **Recordings** — playable inline, linked to the session that produced them;
  metadata (duration, size, codec, resolution, fps) is probed with ffprobe.
- **Match analysis** — verified purchases, sells, rerolls, triples, hero damage, combat
  and placement events on a recording-time timeline; explainable highlight
  scoring and candidate segments that can be edited, accepted or rejected.
  First-place games are analyzed automatically; every session has a manual
  re-analysis action.
- **Video production** — renders full matches and highlight shorts with FFmpeg in
  landscape 1920x1080 or portrait 1080x1920, with ASS subtitles, loudness-normalized
  audio and covers. Tasks persist with retry/cancel; outputs are QC-checked with
  ffprobe before being written to `data/videos`.
- **Profiles** — up to 8 local profiles with isolated sessions and recordings.
- **Recovery** — restarts mark open sessions/recordings `INTERRUPTED` instead of
  leaving them stuck.
- **Desktop UI** — Vue 3 + TypeScript + Pinia dark interface with live WebSocket
  updates, plus a Tauri 2 shell scaffold. Ships in Chinese by default with a
  Chinese/English switcher in the top bar.
- **Diagnostics** — an in-app logs page shows structured application checkpoints
  with level/keyword filters and auto-refresh, so capture issues can be traced
  without opening files.
- **Clean-up** — bad session records can be deleted from the session list or
  detail page. The confirmation dialog can optionally delete the local recording
  file; by default only the database record is hidden and the raw file stays on disk.
- **Mock mode** — explicit `BGS_OBS__MODE=mock` produces real, playable test
  videos for development without OBS.

Phase 4 implements FFmpeg timeline rendering, full-match/highlight shorts and
covers. Not implemented yet: LLM commentary, TTS, and publishing. **No platform
upload (including Bilibili) is supported.**

## Screens

| Session detail | Settings |
| --- | --- |
| ![Session detail](docs/images/session-detail.png) | ![Settings](docs/images/settings.png) |

| Match analysis | Diagnostics |
| --- | --- |
| ![Match analysis](docs/images/session-analysis.png) | ![Diagnostics](docs/images/logs.png) |

| Videos | Recordings |
| --- | --- |
| ![Videos](docs/images/videos.png) | ![Recordings](docs/images/recordings.png) |

| Delete confirmation | Evidence timeline |
| --- | --- |
| ![Delete confirmation](docs/images/delete-dialog.png) | ![Evidence timeline](docs/images/session-analysis-evidence.png) |

## Quick start (Windows 11)

```powershell
# from the repository root
.\scripts\check-env.ps1
.\scripts\setup.ps1
.\scripts\dev-start.ps1          # add -MockObs when OBS is not installed
```

- UI: <http://127.0.0.1:1420>
- API: <http://127.0.0.1:8787> (docs: `/docs`)
- Stop: `.\scripts\dev-stop.ps1`

The interface starts in Chinese. Use the language selector in the top bar to
switch to English; the choice is remembered in this browser.

Requirements: Python 3.12+, Node.js 20 and pnpm 9, FFmpeg/ffprobe on `PATH`.
OBS Studio 28+ with obs-websocket 5.x is needed for real recordings. Rust is only
needed to build the native Tauri shell.

## How capture works

```text
Hearthstone.exe ──psutil──► agent
Power.log ──► tailer (byte offset) ──► parser ──► session + events
                                             └──► OBS recorder ──► recording
                                                    └──► ffprobe metadata
```

1. The agent notices the game process and rescans, because each launch creates a
   new `Logs\Hearthstone_<timestamp>\Power.log`.
2. `CREATE_GAME` opens a session and starts recording.
3. `GAME_ENDED` (or process exit) stops OBS, probes the file and links it to the
   session.
4. A persisted byte offset means a restart resumes without replaying old games.

The log is read as a file only. The app never injects code, hooks the process, or
reads game memory. See [docs/05-game-log-analysis.en.md](docs/05-game-log-analysis.en.md).

## Repository

```text
apps/desktop/          Vue 3 + TypeScript UI and Tauri 2 shell
services/local-api/    FastAPI, SQLAlchemy models, capture agent, tests
docs/                  product, architecture, API, security, test docs, ADRs
scripts/               setup, check-env, dev-start, dev-stop, UI smoke test
data/                  runtime data (git-ignored)
```

## Development commands

```powershell
# backend
.\.venv\Scripts\python -m pytest services\local-api\tests -q
.\.venv\Scripts\python -m ruff check services\local-api\app services\local-api\tests
.\.venv\Scripts\python -m mypy services\local-api\app

# frontend
pnpm --dir apps\desktop typecheck
pnpm --dir apps\desktop lint
pnpm --dir apps\desktop test
pnpm --dir apps\desktop build

# headless UI smoke test (API must be running; uses Edge)
.\.venv\Scripts\python scripts\ui-smoke.py
```

## Documentation

- [01 Product requirements](docs/01-product-requirements.en.md)
- [02 Architecture](docs/02-architecture.en.md)
- [03 Database design](docs/03-database-design.en.md)
- [04 API specification](docs/04-api-specification.en.md)
- [05 Game log analysis](docs/05-game-log-analysis.en.md)
- [06 Video pipeline](docs/06-video-pipeline.en.md)
- [07 Publish adapters](docs/07-publish-adapters.en.md)
- [08 Security](docs/08-security.en.md)
- [09 Test plan](docs/09-test-plan.en.md)
- [10 Deployment](docs/10-deployment.en.md)
- [Architecture decisions](docs/decisions/)

## Status

Phase 0 (foundation), Phase 1 (profiles/workbench), Phase 2 (game detection,
log reading, OBS recording, session linkage, recovery) and Phase 3 (verified
match events, recording-time timeline, explainable highlight scoring and
candidate segments) are implemented. Phase 3 analysis is automatic after a
first-place game and can be triggered manually from the session analysis page.
Verified with real OBS and `Power.log` files. Known gaps:

- One short real-OBS capture is verified; the 20-game real-match acceptance
  campaign is still pending.
- Rust/cargo is missing, so the Tauri bundle was not compiled here.
- Video rendering and publishing remain future phases.

## Version control

The canonical repository is
`git@github.com:wensijia/Battlegrounds-Studio.git`. Runtime data under `data/`,
the Python `.venv/`, and frontend `node_modules/` are ignored; source, docs,
scripts and tests are versioned.

## Safety

- No game memory access, injection, or automation.
- No plaintext credentials; OBS secrets use Windows DPAPI.
- Local API binds to `127.0.0.1` only.
- Publishing requires an explicit human approval record (not yet implemented).

This is a personal, local tool. Hearthstone and Blizzard Entertainment are
trademarks of their respective owners; this project is not affiliated with them.
