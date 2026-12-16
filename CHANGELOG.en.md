> [中文](CHANGELOG.md) · **English**

# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.20.0] - 2026-12-16

### Added

- Full-match templates now have an optional "time-range splicing" switch with a configurable maximum kept-range count (1–16, default 8), default gap action (fast-forward or remove) and fast-forward speed (default 2.0x, range 1.1–8.0); it is mutually exclusive with automatic segmented/uniform speed policies.
- For templates with time-range splicing enabled, triggering full-match generation from session details, the analysis page or a video-library re-render first opens a range-selection dialog on the session footage timeline. Mark multiple kept ranges, choose fast-forward or removal for unmarked gaps, and keep the original recording read-only.
- The time-range splicing dialog now lets each gap independently use fast-forward or removal with its own fast-forward speed, and supports selecting multiple gaps to apply one policy at once. Adding or removing kept ranges preserves existing gap policies where possible; new gaps use the template defaults.
- `POST /api/v1/videos/tasks` accepts and validates `time_splice`; the selection, generated timeline plan and template configuration are persisted with the task and included in its idempotency key. Time-range splicing is available only for full matches.

### Changed

- Recording now stops automatically when the log emits `GAME_ENDED` (the result animation has started): after a default 3-second delay that keeps the result animation's closing frames, without watching for a `LoadingScreen.log` scene unload or waiting for the player to click past the result. The new editable `capture_post_game_delay_seconds` setting (0.5–30.0 s) replaces `capture_post_game_max_wait_seconds`.
- The session list refreshes the current page and filters automatically on `session.ended`; no manual browser refresh is needed.
- Template summaries now expose time-range splicing fields; the API, architecture, database, video pipeline and test-plan documentation were updated.

### Tests

- Added `tests/test_time_splice.py` for mutual exclusion with automatic speed, per-gap fast-forward/removal with independent speeds, gap-boundary alignment validation, kept-range limits and mixed-policy FFmpeg rendering.
- Extended `tests/test_runner_offsets.py` for the configurable tail after the result animation without scene exit; added frontend `tests/timeSplice.test.ts` for range merging, duration estimates and validation, and extended `tests/sessionsView.test.ts` for automatic refresh when a match ends.
- Added frontend `tests/timeSpliceDialog.test.ts` for per-gap settings and multi-select batch application; extended `tests/timeSplice.test.ts` for gap derivation, policy inheritance and gap alignment validation.

## [0.19.0] - 2026-12-16

### Added

- The Sessions page now has a Final rank column: it shows the placement identified from the game log, or Unknown when no placement has been identified.
- Added a visible explanation of confidence on the Sessions page: it reflects how reliably the parser detected the session and is an indicator of detection quality, not a win rate, rank or analysis score.
- Sessions on the current page can now be selected for batch deletion, optionally deleting their local recording files too. Added the idempotent `POST /api/v1/sessions/batch-delete` endpoint, scoped to the active profile, returning deleted IDs, missing/already-deleted IDs and file deletion results.

### Tests

- Added `tests/sessionsView.test.ts` (final ranks and confidence explanation, selecting across rows, batch deletion, the file deletion option and partial-failure warnings) and backend batch deletion tests (profile isolation, idempotent retries, explicit opt-in for file deletion, empty ID validation).

## [0.18.1] - 2026-12-15

### Fixed

- Fixed the cover "Enabled" checkbox reverting after saving a template to the profile with the cover disabled. The local API now persists the full cover configuration and honors the template setting when deciding whether to generate a cover.
- Moved the cover card before the opening card in Templates so the configuration order matches the rendered video structure.

## [0.18.0] - 2026-12-15

### Added

- The cover card in Templates now has an Enabled checkbox. Unchecking it makes renders from that template skip the cover image and leaves `video_asset.cover_path` empty.
- Cover title/subtitle overrides, evidence text, brand badge/text, display toggles for hero/rank/duration/date/evidence, and background, accent, title, body and footer colors are all configurable in the template. Templates without a `cover` section default to an enabled cover. The built-in template is now version `1.5.0`.

### Tests

- Added `tests/test_cover.py` (cover text/color overrides, color validation, old templates defaulting to enabled) and extended `tests/test_full_replay.py` to verify cover settings persist through the template API and a disabled cover produces no file and an empty `cover_path`.

## [0.17.0] - 2026-12-15

### Added

- The outro card in Templates now has an Enabled checkbox. Saving with it unchecked omits the outro segment and its duration, and skips outro asset validation and rendering. The built-in template is now version `1.4.0` (`outro.enabled` defaults to `true`); templates without the field still enable the outro, and the legacy `outro.mode = "none"` still means no outro.

### Tests

- Extended `tests/test_full_replay.py`: a disabled outro reports `outro_ms == 0`, emits no `OUTRO` segment, prepares no outro assets, and is verified in a full render.

## [0.16.0] - 2026-12-14

### Added

- The BGM picker for match rendering now has a Drives list and Recent paths: Windows drive letters (with volume label and drive kind) appear at the top and jump on click; recently browsed folders and chosen files are remembered, and can be selected with a click, confirmed with a double click, removed one by one or cleared. Without an initial path the picker opens in the last-used folder, reducing manual typing.
- Added the read-only `GET /api/v1/system/drives` endpoint returning `{drives: [{name, path, label, kind}]}`.

### Tests

- Extended `tests/test_file_browser.py` (drive formatting/sorting, drives endpoint) and added frontend `tests/pickerHistory.test.ts` (dedupe, length cap, remove/clear, malformed data ignored, last directory).

## [0.15.0] - 2026-12-14

### Added

- The video library can delete rendered assets: each asset card has a Delete button and the confirmation dialog offers "Also delete the local rendered file". Only files this app generated (under `data/videos` and `data/covers`) are removed; files on other paths are kept and reported, and raw recordings are never touched.
- BGM selection at render time can browse local files: the BGM fields on the detail and analysis pages gained a Browse button that opens a read-only folder picker with parent navigation, absolute-path entry and an audio-extension filter; the chosen file is written back as an absolute path.

### Changed

- Added the read-only `GET /api/v1/system/browse` endpoint returning subfolders and files of a directory (audio suffixes by default) for the local file picker.
- Added `DELETE /api/v1/videos/assets/{asset_id}` with an optional `delete_files` parameter.

### Tests

- Added `tests/test_video_assets.py` (keep files by default, delete files, refuse files outside the data root, 404 for missing assets) and `tests/test_file_browser.py` (default folder, file input lists its parent, extension filtering, invalid path rejection).

## [0.14.0] - 2026-12-14

### Added

- Automatic analysis now runs on a background task queue: the capture agent owns a single-worker queue, session finalization and recording verification only enqueue work, de-duplicated by `session_id`, and startup re-enqueues the 3 most recent "recording completed, first place, analysis still `PENDING`" sessions. The next game's recording is no longer delayed by the previous game's analysis, and the same input is never analyzed twice.
- `GetRecordStatus` is queried before `StartRecord`: when OBS is already recording (leftover output or a manual recording) the existing output is adopted and its file is collected by the same `StopRecord` instead of failing to start.
- `StartRecord` retries are configurable through `BGS_OBS__START_ATTEMPTS` (default 3) and `BGS_OBS__START_RETRY_SECONDS` (default 2, linear backoff).

### Tests

- Added `tests/test_analysis_queue.py` (queue de-duplication, eligibility filtering, startup recovery) plus coverage for adopting an active recording, configurable retry counts and queued auto analysis.

## [0.13.0] - 2026-12-14

### Added

- The settings page gained an External tools card showing the resolved ffmpeg / ffprobe paths, with a warning and a `BGS_FFMPEG_PATH` / `BGS_FFPROBE_PATH` hint when they are missing. `GET /api/v1/agent/status` now returns a `tools` block (`ffmpeg`, `ffprobe`, `missing`); misses are cached for 10 seconds so polling does not scan the disk constantly.
- When a verified recording is a first place, `analysis_auto_first_place` triggers one `AUTO_FIRST_PLACE` analysis, matching the normal finish path.

### Fixed

- A rejected `StartRecord` (for example the "unknown error" left by an unclean previous output) or a dead connection now rebuilds the OBS client and retries up to 3 times (2 s then 4 s backoff). Each failure logs `obs_start_failed` instead of immediately failing the game.
- A recording that heals on a later verification round is no longer marked `FAILED`: only rows still unverified when the loop ends are failed.

### Tests

- Added coverage for `StartRecord` retries and exhaustion, the negative tool cache, the `tools` block on `/agent/status`, and auto analysis after verification for first place versus other ranks.

## [0.12.2] - 2026-12-14

### Fixed

- Fixed two consecutive recordings being reported as failed: after `StopRecord`, any ffprobe failure marked the recording `FAILED` even though the file was intact, and the real reason was discarded in favour of "file is missing or not a playable video". The probe reason is now preserved (ffprobe missing / exit code / file absent / size not stable) and the finalize window grew from 20 seconds to a configurable 60 seconds (`BGS_OBS__FINALIZE_TIMEOUT_SECONDS`).
- Added background recording verification: when the file exists but cannot be verified yet, the recording is marked `PENDING` and the capture agent retries with backoff, filling in duration, size, codec, resolution and fps. A successful check flips it to `COMPLETED`; only exhausted retries mark it `FAILED`, keeping the reason. Historical records with the same failure are healed on startup.
- Added shared ffmpeg/ffprobe resolution: `BGS_FFMPEG_PATH`/`BGS_FFPROBE_PATH` overrides first, then PATH, then well-known WinGet, Chocolatey, Scoop and `Program Files` locations, so a long-lived terminal with a stale PATH can no longer hide ffmpeg from the API. Startup logs the result (`tooling_ready`/`tooling_missing`).
- Replayed the two affected recordings against their real files to repair the database rows; the files themselves were never modified.

### Tests

- Added `tests/test_tooling.py` and `tests/test_runner_verification.py`, and extended `tests/test_obs_recorder.py` to cover probe reasons, an existing but unverifiable file, and OBS returning no path.

## [0.12.1] - 2026-12-14

### Fixed

- Fixed rendering failing when the `game` track is disabled and no BGM is selected: a pure-silence mix made `loudnorm` measure `-inf`, causing the second pass to fail. Expected silence now skips loudness normalization and loudness QC while still producing a silent AAC track.
- Added a regression test for silent videos: task completion, audio-stream presence and a `PASS` QC result.

## [0.12.0] - 2026-12-14

### Added

- The video library now offers a Re-render action for generated full matches. It forces a new task from the current template configuration while keeping the old video and user files intact.
- Full-match render idempotency now includes a template configuration hash. After a template change, triggering rendering again creates a new task instead of reusing the old one even without an explicit force flag.

### Tests

- Added an API test for a template change creating a new task, plus type checks and a production build for the new action.

## [0.11.0] - 2026-12-14

### Added

- BGM selection moved from templates to render time: a render request can carry up to two absolute BGM paths mapped to `bgm_a`/`bgm_b`; templates now only keep volume, fades and ducking. BGM inputs were added to both full-match render entry points on the session detail and analysis pages.
- Log-based recording now starts lazily: `GAME_STARTED` creates the session and pending recording, while OBS starts on the first non-snapshot minion purchase. Process fallback without logs still records immediately. Analysis timelines exclude pre-recording events such as hero selection.

### Fixed

- Render idempotency no longer includes plan generation time, so identical inputs reuse one task; changing BGM paths creates a new task.

## [0.10.0] - 2026-12-13

### Added

- Added a uniform speed mode to template speed policies, mutually exclusive with segmented speed. When enabled, the whole game body is rendered at one configurable speed with all footage preserved; opening and outro durations are unchanged and target-duration solving is not used.
- Uniform speed is stored in `speed.uniform.enabled` and `speed.uniform.speed`; the built-in template is now version `1.3.0`. Template changes mark saved plans `stale` and require recalculation.
- The analysis page now shows the active plan mode. Uniform plans contain one BODY segment and still support manual speed/lock edits that never write back to the template.
- Templates now enable uniform speed by default and list it first; the card shows only the inputs belonging to the selected mode while keeping the two modes mutually exclusive.

### Tests

- Added tests for uniform planning, mode exclusivity, manual speed bounds, and API summary/plan responses.

## [0.9.1] - 2026-12-13

### Fixed

- Fixed FFmpeg failing to start on Windows (`WinError 206: filename or extension is
  too long`): a 120-segment speed plan produced a `-filter_complex` graph of about
  32,405 characters, exceeding the 32,767-character Windows command-line limit once
  other arguments were added. Graphs longer than 16,000 characters are now written
  to `work_dir/filter_complex.txt` and passed with `-filter_complex_script`; the
  loudness measurement graph uses `measure-filter.txt` the same way, while short
  graphs stay inline.
- Added a regression test that forces the script path through a real render and
  asserts both script files are produced.

## [0.9.0] - 2026-12-13

### Added

- Speed Planning Engine: reads the Phase 3 event timeline and splits the full match
  into contiguous segments by type (key recruit 1.0x, normal recruit 2.0x, long
  thinking 3.0x, no-op waiting 5.0x, combats and the final fight 1.0x, combat result
  1.0–1.5x). Key actions keep a configurable context window and no gameplay is
  removed.
- Template `speed` policy: target duration (10 minutes by default),
  `CONTENT_FIRST`/`TARGET_DURATION`, per-type speeds and bounds, maximum speed,
  event protection, thinking/idle thresholds and high-speed game-audio handling;
  the Templates page gains a “Speed policy” card.
- Playback-plan API and `video_playback_plan` table:
  `GET/POST/PUT /sessions/{id}/playback-plan`, stored per session and template.
  Manual speed edits and 1.0x locks only affect that plan; template changes return
  `stale` and require regeneration.
- Analysis page “Speed timeline”: estimated/target duration, warnings, segment bar,
  per-segment speed and lock, save, and render the full match from the plan.
- FFmpeg segmented speed-up: video `trim + setpts` with dynamic concat, game audio
  `atrim + atempo` (pitch preserved) and matching concat, BGM on the output
  timeline. Single encode pass, NVENC retained, QC uses the sped-up duration.

### Changed

- Full-match tasks reuse the saved plan (computing and saving one when absent) and
  snapshot it into `timeline_json`; the plan hash is part of the idempotency key, so
  re-rendering after an edit creates a new task.
- The built-in template moves to `1.2.0`; templates without `speed` keep speed-up
  disabled and behave as before.

### Tests

- Added `tests/test_speed_plan.py` (12 cases), `tests/test_playback_plan_api.py`
  (3 cases) and a speed-ramp render case; 102 backend tests pass, ruff and mypy are
  clean. Frontend typecheck, lint, vitest (9 cases) and build pass. The three-recording
  manual acceptance checklist lives in `docs/09-test-plan.md`.

## [0.8.2] - 2026-12-12

### Fixed

- Templates: the template description is now a full-width multi-line field (three
  rows, vertically resizable) instead of a narrow half-column input.

## [0.8.1] - 2026-12-12

### Fixed

- Full-match renders no longer fail the true-peak check (`QC failed: true_peak`).
  The root cause was AAC quantisation overshoot at 192 kbps on dense game audio:
  the encoded true peak measured about 2 dB above the pre-encode signal even after
  `loudnorm` hit -1 dBTP. The template now defaults to 256 kbps AAC and a safety
  `alimiter` with 1.5 dB of headroom follows `loudnorm`. Re-rendering the same
  30-minute 2560x1440@60 recording produced -1.5 dBTP at -15.4 LUFS and passed QC.
- Quality-check failures now name the failing check with its measured value (e.g.
  `true_peak (-0.2 dBTP vs -1.0)`) and log a `video_qc_result` event for diagnosis.

### Changed

- Render task progress nodes follow the UI language (queued, preparing assets,
  timeline ready, encoding, finalizing); the database keeps stable English progress
  codes so the English UI is unchanged.

## [0.8.0] - 2026-12-12

### Added

- Template management page (`/templates`) with a sidebar entry: lists built-in and
  custom templates per profile and edits the opening, call to action, outro, HUD,
  audio tracks and mix, loudness targets and output settings. Supports creating a
  new template, saving a copy of an existing one and discarding changes.
- `DELETE /api/v1/videos/templates/{id}` removes the profile configuration. When a
  built-in template with the same id exists the profile falls back to it, otherwise
  the custom template is deleted. Template summaries gained a `builtin` flag to tell
  a profile override apart from a purely custom template.
- Advanced JSON import: paste a complete template JSON, validate it, load it as a
  draft and save. This prepares the path for turning reference-video analysis into a
  template. The page states that reference-video analysis is still planned: this
  version never analyses videos automatically and never copies third-party footage
  or music into a template.
- The full-match action on a session now offers a template picker: custom templates
  render through the same pipeline, always landscape, with
  `battlegrounds_full_replay` still the default.
- Sessions list page size is selectable (25 / 50 / 100) and remembered locally;
  paging and filtering keep the current table instead of flashing the skeleton.

### Changed

- A template id is immutable after creation, and a new template is only written to
  the profile after schema validation and an explicit save.
- Templates are no longer API-only: custom templates and built-in overrides use the
  same validation and persistence path.

### Tests

- Added cases for custom template creation/deletion, built-in fallback and schema
  validation; 86 backend tests pass, mypy and ruff are clean.
- Frontend typecheck, lint, unit tests and build pass.

## [0.7.0] - 2026-12-12

### Added

- `battlegrounds_full_replay` full-match template: pink opening text package, the
  complete match body, a call to action, outro material and a fade to black. Every
  duration and style comes from
  `services/local-api/templates/battlegrounds_full_replay.json`.
- Template management: `GET/PUT /api/v1/videos/templates` stores schema-validated
  per-profile overrides; new `video_template` table plus
  `video_task.template_id` and `video_asset.template_id`.
- Independent audio tracks: game audio, BGM A, BGM B and a reserved AI voice track,
  each with volume, start/end and fades; overlapping BGM provides switching and
  `sidechaincompress` ducks the music under game audio. Two-pass `loudnorm` reaches
  -14 LUFS with true peak at -1 dBTP, AAC 48kHz 192kbps.
- Low-presence HUD watermark (nickname, date, match number, brand), fully disableable.
- `h264_nvenc` is preferred with an automatic `libx264` fallback; output resolution
  follows the source and never upscales 720p/360p material into 1080p.
- The video library lists available templates with opening/call-to-action/outro
  durations and loudness targets, and each asset shows the template that made it.

### Changed

- Full matches are always 16:9 landscape; portrait is reserved for highlight shorts.
- Full matches no longer overlay event subtitles by default so the game screen stays
  unobstructed.
- QC now also checks sample rate, AAC, integrated loudness and true peak.

### Tests

- Added `tests/test_full_replay.py` (12 cases) covering no-upscale sizing,
  profile-scoped template overrides and validation, segment durations and audio
  graph, BGM + image outro rendering, two overlapping BGM tracks, video outro,
  loudness/peak, fade to black, independent track mute and the template API.
- 83 backend tests pass; frontend typecheck, lint and unit tests pass.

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
