> [中文](03-database-design.md) · **English**

# 03 — Database Design

SQLite, one database at `<data_root>/battlegrounds.db`. SQLAlchemy 2 declarative
models, Alembic migrations, WAL mode, foreign keys enabled, 5 second busy timeout.
Timestamps are stored as naive UTC and returned timezone-aware by the
`UTCDateTime` type decorator.

## Conventions

- IDs are prefixed strings (`prof_`, `sess_`, `evt_`, `rec_`, `cfg_`, …).
- Every business row carries `profile_id` where the concept belongs to a player.
- Soft delete is used for profiles (`deleted_at`); hard deletes are reserved for
  rows that never reference user files.
- `created_at`/`updated_at` come from `TimestampMixin` except for append-only
  tables (`game_event`, `review_record`).
- JSON columns use SQLite's JSON type. Do not store secrets in them.

## Tables

### `user_profile`

`id`, `display_name` (≤80), `avatar_path`, `is_active`, `settings_json`,
`deleted_at`, timestamps. Exactly one active profile at a time (enforced by the
service layer). Deleting reassigns the active flag and hides the profile from
list endpoints without touching its sessions.

### `device`

`id`, `profile_id`, `device_name`, `hostname`, `agent_version`, `last_seen_at`,
`status`. A single local device is seeded per profile. Reserved for future
multi-device capture.

### `game_session`

`id`, `profile_id`, `device_id`, `game_mode`, `started_at`, `ended_at`,
`result_rank`, `hero_id`, `hero_name`, `game_build`, `recording_status`,
`analysis_status`, `highlight_score`, `summary_json`, `log_path`,
`log_start_offset`, `source`, `confidence`, `stop_reason`, `error_message`,
timestamps.

Indexes: `(profile_id, started_at)`, `(profile_id, ended_at)`.
`source` is `LOG`, `PROCESS_FALLBACK` or `MANUAL`; `confidence` reflects parser
certainty (0.9 for a normal `LOG` start, 0.5 for a process fallback). It is an
indicator of detection quality, not a win rate, rank or analysis score. `result_rank`
is the final placement parsed from the game result, or null when it was not identified.

### `game_event`

`id`, `session_id`, `event_type`, `event_time`, `video_time_ms`,
`recording_time_ms`, `source`, `confidence`, `payload_json`, `parser_version`,
`evidence_level`, `verification_status`, `raw_reference`, `raw_line`,
`source_line_no`, `is_key`, `dedupe_key`, `run_id`, `created_at`.
`raw_line` is only populated when `privacy_keep_raw_lines` is enabled.
`recording_time_ms` is the event position inside the recording, clamped to
`[0, recording.duration_ms]`. `(session_id, dedupe_key)` is unique so a re-run
cannot duplicate an event. Events are append-only; the timeline is ordered by
`event_time`, then id.

### `recording`

`id`, `profile_id`, `session_id` (unique), `source_path`, `output_path`,
`duration_ms`, `file_size`, `codec`, `resolution`, `fps`, `status`, `checksum`,
`source`, `started_at`, `ended_at`, `error_message`, timestamps.

One recording per session. `status` follows `PENDING → STARTING → RECORDING →
STOPPING → COMPLETED`, with `FAILED`, `INTERRUPTED` and `UNAVAILABLE` as terminal
states. Source paths are preserved; generated assets live elsewhere.

### `log_source_state`

`id`, `path` (unique), `profile_id`, `offset_bytes`, `file_size`, `file_identity`,
`updated_at`. Stores the last byte read per Power.log, so a restart resumes
incrementally instead of replaying a whole game.

### `analysis_run`

`id` (`run_`), `profile_id`, `session_id`, `status`, `trigger_kind`,
`parser_version`, `idempotency_key` (unique), `retry_count`, `started_at`,
`completed_at`, `stats_json`, `error_code`, `error_message`, timestamps.
One row per analysis attempt; `trigger_kind` is `MANUAL` or
`AUTO_FIRST_PLACE`. A completed run is reused unless the caller forces a new one.

### `highlight`, `video_task`, `video_asset`, `review_record`

Phase 3 writes candidate ranges to `highlight` (`profile_id`, `start_ms`,
`end_ms`, `score`, `highlight_type`, `title`, `reason`, `status`, `event_ids_json`,
`confidence`, `metadata_json`, `edited_at`). Proposals are `PROPOSED`; the editor
may set `EDITED`, `ACCEPTED` or `REJECTED`.

Phase 4 uses `video_task` for render jobs: `task_type` (`FULL_MATCH`/`SHORT`/`COVER`),
`orientation`, `template_id`, `template_version`, unique `idempotency_key`,
`highlight_id`, `timeline_json`, `params_json`, `output_path`, `progress`,
`progress_message`, `retry_count`, `cancel_requested` and error fields. For full
matches `timeline_json` is a version `2.0` segment plan
(OPENING/BODY/INTERACTION/OUTRO) plus resolved audio tracks and placeholders.
`timeline_json` is a version 2.0 segment plan (OPENING/BODY/INTERACTION/OUTRO; with
speed enabled the BODY is split into multiple segments carrying
`source_start_ms/source_end_ms/speed/segment_type`) and embeds the `speed_plan`
snapshot; `params_json` records the plan hash, strategy, target duration and
estimated output length. Full-match tasks with time-range splicing use the
`TIME_SPLICE` strategy, `timeline_json` stores `TIME_SPLICE_KEEP` /
`TIME_SPLICE_GAP` segments, and `params_json.time_splice` stores the render
request's selection, per-gap policies (`REMOVE` or independently sped
`FAST_FORWARD`) and generated plan; raw recordings are unaffected.
`video_asset` stores the output path, duration, resolution, size, cover, orientation,
`template_id`, `quality_status` and `quality_report_json`. `review_record` remains
reserved for publishing approval.

### `video_template`

`id` (`vtpl_`), `profile_id`, `template_id`, `name`, `version`, `config_json`,
timestamps; unique on `(profile_id, template_id)`. Built-in templates come from
`services/local-api/templates/*.json`; this table only stores schema-validated
per-profile overrides. Every row belongs to a profile. `config_json.speed` holds
the speed policy (target duration, strategy, per-type defaults, protection
context, idle thresholds and high-speed audio handling).
`config_json.time_splice` holds the manual time-range splicing switch, maximum
segment count, default gap action and fast-forward speed; it is mutually
exclusive with automatic speed policies. This configuration lives in the
template JSON, with no new table or column.

### `video_playback_plan`

`id` (`vplan_`), `profile_id`, `session_id`, `template_id`, `template_version`,
`config_hash`, `strategy`, `target_duration_ms`, `source_duration_ms`,
`output_duration_ms`, `reachable`, `segments_json`, `warnings_json`, `edited_at`
and timestamps; unique on `(session_id, template_id)`. Stores the speed plan for
one session and template. Manual speed edits and locks only touch this table and
never write back to the template; `config_hash` marks a plan stale after template
changes.

### `publish_account`, `publish_task`

Credential references and publish attempts. `credential_ref` names a DPAPI
secret; no token is stored in the database. These tables are intentionally
unused until a publishing adapter is implemented and approved.

### `system_config`

`id`, `scope`, `config_key`, `value_json`, `encrypted_value`, timestamps. Unique
on `(scope, config_key)`. Runtime settings use scope `global` and dotted keys such
as `capture.log_dir`. OBS passwords are never written here.

## Migrations

`services/local-api/migrations/versions/8109e6c872c1_initial_schema.py` creates all
tables. The API runs `alembic upgrade head` at startup when `BGS_AUTO_MIGRATE=true`
(default in dev). Manual commands:

```powershell
cd services\local-api
..\..\.venv\Scripts\python -m alembic upgrade head
..\..\.venv\Scripts\python -m alembic revision --autogenerate -m "change"
```

## Backup and reset

The database and raw recordings are user data. To back up, stop the app and copy
`data\` (or the configured data root). To reset a development environment, delete
`data\battlegrounds.db` and the `data\recordings` folder; never delete a user's
data root automatically.


## Session deletion

`game_session.deleted_at` is a soft-delete marker. Deleting a match from the UI
sets this timestamp and excludes the session (and its recordings, events and
segments) from all profile-scoped lists and statistics. Raw video files are
never deleted by the application.
