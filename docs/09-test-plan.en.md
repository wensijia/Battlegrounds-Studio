> [中文](09-test-plan.md) · **English**

# 09 — Test Plan

## Automated checks

Run from the repository root:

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
```

Latest local results: **71 backend tests passed**, **6 frontend tests passed**,
ruff clean, mypy clean (75 source files), vue-tsc clean, ESLint clean, production
build succeeds (76 modules).

## Backend coverage

| File | What it proves |
| --- | --- |
| `tests/test_api.py` | health + request id, error envelope, seeded profile, profile CRUD/duplicate/blank, per-profile session isolation via `X-Total-Count`, config PATCH, invalid log dir rejection, dashboard warning, directory listing |
| `tests/test_parser.py` | full event lifecycle, log timestamps on every event, pre-game lines ignored, duplicate `GAME_ENDED` suppression, parser reset between games |
| `tests/test_tailer.py` | append + partial line buffering, missing file, truncation/rotation, max-bytes chunking |
| `tests/test_models.py` | `game_event` insert without an explicit `created_at` (regression) |
| `tests/test_obs_recorder.py` | OBS finalize race: ffprobe polling waits for a stable, playable file before marking a recording complete |
| `tests/test_log_discovery.py` | timestamped launch folders are watched before `Power.log` exists; a folder with the log wins; direct layout is not mistaken for a session folder |
| `tests/test_runner_offsets.py` | live-game rewind: `CREATE_GAME` is used when no terminal marker follows, finished games are not replayed |
| `tests/test_scoring.py` | explainable segment scoring, merge, recording bounds, empty timeline |
| `tests/test_analysis_api.py` | analyze → timeline/highlights, segment PATCH, idempotent run, forced re-analysis |
| `tests/test_video.py` | full-match/portrait render, QC, idempotency, retry, raw hash preservation, ASS, 10-source acceptance |
| `tests/test_full_replay.py` | output size never upscales, profile-scoped template overrides and validation, opening/interaction/outro durations and audio graph, single/multiple BGM supplied by render request, image outro render, video outro, -14 LUFS/-1 dBTP, fade to black, independent track mute, expected-silence render with all tracks disabled, template API, custom template create/delete with built-in fallback, full-match render with a custom template |
| `tests/test_speed_plan.py` | combat pairing and final-fight marking, event protection and evidence levels, idle/thinking thresholds, gap-free coverage, reachable/unreachable targets, uniform single-segment planning and mode exclusivity, manual speed and lock edits, source/output mapping |
| `tests/test_playback_plan_api.py` | plan generate/get, manual edit persistence and out-of-range rejection, uniform-speed API summary and plan, stale after template change, task uses the saved plan, and plan content/template config/BGM paths change the idempotency key and create a new task |
| `tests/test_runner_offsets.py` | log session waits for the first live minion purchase before recording, snapshot purchase does not trigger, fallback records immediately, late attach and scene-exit offsets |
| `tests/test_auto_analysis.py` | rank-1 completed session triggers `AUTO_FIRST_PLACE` analysis automatically |
| `tests/test_api.py` (delete/logs) | soft-deleted sessions disappear from lists and 404 by id; `/logs` parses JSON entries and filters by level/keyword |

### Speed-ramp manual acceptance

Use three real recordings of 25+ minutes (mixed recruiting/combat, long waits, several
key actions and a final fight, multiple BGM tracks). Generate the plan on the analysis
page, render the full match and verify: recruiting is accelerated, key actions and
combats stay at 1x, the final fight is intact, the target duration drives the plan,
unreachable targets explain why, audio/video stay in sync, BGM does not change speed,
source/output mapping is accurate, and speed/lock edits affect the next render. Also
switch a template to uniform speed and verify the whole game body plays at one speed
with no footage removed, opening/outro durations are unchanged, game audio follows
that speed, and BGM stays independent. Attach the results to the release notes.

Tests use a temporary data root, a disabled agent, and mock OBS. They never touch
the developer's real database.

## Frontend coverage

`tests/format.test.ts` covers byte/duration/date formatting, relative time and
title casing. `tests/timeline.test.ts` covers segment output duration, opening
offset and the estimated output length. Locale-dependent assertions are written to pass on both English and
Chinese Windows.

The UI language check is manual: the app must start in Chinese, switch to English
from the top bar, keep the choice after a reload, and never show untranslated
message keys.

## Manual end-to-end checklist

1. `.\scripts\check-env.ps1` — required tools OK.
2. `.\scripts\dev-start.ps1 -MockObs` for a mock run, or
   `.\scripts\dev-start.ps1` with OBS running for a real capture — UI opens at
   `http://127.0.0.1:1420`.
3. Dashboard shows the seeded profile, OBS `CONNECTED` (real or `MOCK`), and a
   warning when Power.log is missing.
4. With Hearthstone running, wait for `GAME DETECTED`; start/join a game.
5. In the UI, Sessions shows a `LOG` session with confidence 90% while recording.
6. Finish the game. The session ends, the recording row becomes `COMPLETED`, and
   the detail page plays the MP4 with an event timeline.
7. Open Recordings: the card plays inline; "Open session" links back.
8. Switch profiles: the previous profile's sessions/recordings disappear; create,
   rename and delete a profile.
9. Restart the API mid-recording; after restart the session is `INTERRUPTED`
   with `AGENT_RESTART`, never stuck in `RECORDING`.
10. `.\scripts\dev-stop.ps1` — ports 8787/1420 are released.

The current development machine has already exercised steps 1–7 with a real
Hearthstone `Power.log`, real OBS Studio 5.7.6 and a synthetic game for a full
start→record→stop cycle (2560x1440 60 fps H.264, probed after OBS finished
muxing). A 20-game real session campaign is still pending.

## Real-game acceptance campaign (20 games)

Preflight, once per machine:

1. OBS is running with WebSocket enabled; store its password in Settings.
2. `log.config` enables `Power.log` (see docs/05) and Hearthstone was restarted
   after writing it.
3. `.\scripts\dev-start.ps1` (no `-MockObs`) and open <http://127.0.0.1:1420>.
4. Dashboard shows game process detected, OBS connected, and `Power.log` OK.

For each of 20 games, record the session ID, start/end time, recording status,
duration, file size and any anomaly in a table:

| # | Session | Recording | Duration | Playable | Events | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | | | | | | |

A game passes when:

- exactly one `LOG` session is created (no duplicates, no fallback session);
- OBS recording starts within a few seconds of game start;
- the session ends after the game result with stop reason `GAME_ENDED`;
- the recording is `COMPLETED`, probes with a duration, and plays start to finish;
- the event timeline is ordered and contains at least start, turn, hero and end;
- the recording file is still linked after an API restart.

Investigate any `FAILED`/`INTERRUPTED` recording and keep its log excerpt in
`data/logs/app.log`.

## Smoke test with screenshots

```powershell
.\.venv\Scripts\python scripts\ui-smoke.py
```

Requires the API on port 8787 and Microsoft Edge (Playwright channel `msedge`).
It visits every route, fails on page errors, and writes screenshots to
`data/screenshots/`.

## Known gaps

- One short real-OBS capture is verified; sustained capture over 20 real games,
  scene validation and disk throughput are still pending.
- Rust/cargo is not installed, so the Tauri bundle was not compiled here; the
  scaffold, icons and config are present.
- Log format changes across Hearthstone builds are not automatically detected;
  parser fixtures are synthetic and based on stable markers.
- No load/performance tests; the agent handles one local game at a time.
- Publish, render, LLM and TTS paths have no tests because they are not
  implemented.

## Definition of done for a change

- Unit tests added or updated for new behavior.
- Backend: ruff + mypy + pytest clean.
- Frontend: typecheck + lint + vitest + build clean.
- Docs and CHANGELOG updated when behavior or contracts change.
- No new plaintext secret, no new game-process interaction.
