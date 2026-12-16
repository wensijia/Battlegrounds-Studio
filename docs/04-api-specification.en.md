> [中文](04-api-specification.md) · **English**

# 04 — API Specification

Base URL: `http://127.0.0.1:8787/api/v1`. OpenAPI: `/docs`, schema:
`/openapi.json`. All endpoints are local-only and bound to loopback by default.

## Envelope and errors

Successful responses return their resource directly. Errors always use:

```json
{
  "error": {
    "code": "PROFILE_NAME_TAKEN",
    "message": "A profile with that name already exists",
    "details": null
  },
  "request_id": "req_ab12cd34ef56"
}
```

`X-Request-ID` is echoed on every response and included in error bodies. Common
codes: `NOT_FOUND` (404), `PROFILE_NAME_TAKEN` (409),
`PROFILE_LIMIT_REACHED` (409), `NO_ACTIVE_PROFILE` (404), `VALIDATION_ERROR`
(422), `PATH_OUTSIDE_DATA_ROOT` (400), `UNAVAILABLE` (503), `INTERNAL_ERROR` (500).

`422` bodies include `details.errors` from pydantic. The desktop client maps a
network failure to `API_UNREACHABLE`.

## Health and metadata

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | `status`, `version`, `time`, `database`, `data_root`, `agent_running`, `obs_mode` |
| GET | `/system/directories` | data root plus folder rows: key, path, exists, files, bytes |
| GET | `/system/browse?path=&extensions=` | read-only directory listing for the local file picker; returns `{path, parent, directories, files}` |
| GET | `/system/drives` | enumerates local drives (Windows drive letters); returns `{drives: [{name, path, label, kind}]}` |

`/system/browse` defaults `path` to the user home directory and requires an absolute
path; passing a file path lists its parent folder. `extensions` is a comma-separated
suffix list (leading dot optional) and defaults to audio suffixes; directories are
always listed.
`/system/drives` reports `kind` as `fixed`, `removable`, `network`, `cdrom`, `ramdisk`
or `unknown`; `label` is an empty string when the volume label cannot be read, and
non-Windows environments return an empty list.

## Profiles

| Method | Path | Body / Notes |
| --- | --- | --- |
| GET | `/profiles` | `{items, active_profile_id, max_profiles}` |
| POST | `/profiles` | `{display_name}` → 201; first profile becomes active; max 8 |
| GET | `/profiles/{id}` | |
| PATCH | `/profiles/{id}` | `{display_name?}` |
| POST | `/profiles/{id}/activate` | activates and returns the profile |
| DELETE | `/profiles/{id}` | soft delete; recordings are preserved |

Names are trimmed, 1–80 characters, unique case-insensitively among live
profiles. Deleting the active profile activates another live profile when one
exists.

## Configuration

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/config` | `{values, defaults, editable, environment, data_root, obs_mode, agent_enabled}` |
| PATCH | `/config` | flat object; only supplied keys change |

Editable keys and defaults:

```json
{
  "capture_auto_record": true,
  "capture_fallback_record": true,
  "capture_fallback_seconds": 20,
  "capture_poll_seconds": 2,
  "capture_post_game_delay_seconds": 3.0,
  "capture_log_dir": null,
  "privacy_keep_raw_lines": false,
  "ui_theme": "dark"
}
```

`capture_log_dir` must be an absolute existing directory; otherwise the API
returns 400 `PATH_OUTSIDE_DATA_ROOT` (the code is reused for external-path
validation). Changing it triggers a log-source rescan and a `config.updated`
event.

`capture_post_game_delay_seconds` accepts 0.5–30 seconds and defaults to 3.0 s.
`GAME_ENDED` marks the start of the result animation; the recorder stops
automatically after this delay instead of waiting for a `LoadingScreen.log`
scene unload or for the player to click past the result.

## Dashboard

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/dashboard` | profile, profiles_total, stats, agent status, disk usage, recent sessions/recordings, warnings |

Warnings are human-readable strings: no profile, agent disabled/not running, OBS
disconnected, Power.log missing.

## Sessions

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/sessions?limit=25&offset=0&status=` | array; total in `X-Total-Count`; scoped to active profile |
| GET | `/sessions/{id}` | adds `recording`, `event_counts`, `highlights` |
| GET | `/sessions/{id}/events` | ordered `GameEventOut[]` |
| DELETE | `/sessions/{id}?delete_files=false` | soft-deletes the session; optional `delete_files=true` removes only the finalized recording file |
| POST | `/sessions/batch-delete` | body `{session_ids, delete_files}`; soft-deletes sessions visible to the active profile, safe to retry |

Sessions from another profile return 404, never another profile's data.

For batch deletion, `session_ids` must contain 1–200 non-empty strings; the server
trims whitespace and removes duplicates. The response contains `message`,
`requested`, `deleted`, `deleted_ids`, `missing_ids`, `files_deleted` and
`file_errors`. Unknown, already soft-deleted or other-profile IDs are returned in
`missing_ids` instead of failing the request. `delete_files` defaults to `false`;
only when explicitly set to `true` does it remove each selected session's finalized
recording output file (or source path when there is no output path), deleting a
shared path only once. The session records are still hidden if some file deletions
fail; those errors are listed in `file_errors`.

## Analysis

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/sessions/{id}/analysis` | session, latest `analysis_run`, segments, summary |
| GET | `/sessions/{id}/timeline` | events with `recording_time_ms`, `is_key`, `evidence_level`, `verification_status`, `raw_reference` |
| GET | `/sessions/{id}/highlights` | candidate segments for the session |
| POST | `/sessions/{id}/analyze` | body `{force}`; manual trigger, idempotent unless forced |
| GET | `/analysis/runs/{run_id}` | persisted run status, stats and error |
| GET | `/analysis/rules` | active scoring weights and segment options |
| GET | `/events/{id}` | single event with raw line when retained |
| PATCH | `/highlights/{id}` | `{start_ms, end_ms, status}`; clamps to recording bounds |

Analysis never mutates the raw recording. Events are scoped through the session's
profile; cross-profile IDs return 404.

## Diagnostics

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/logs?limit=300&level=ERROR&q=` | tail of the JSON `app.log`; newest first; `level` is `INFO`, `WARNING`, or `ERROR` |

## Videos

| Method | Path | Description |
| --- | --- | --- |
| POST | `/videos/tasks` | `{session_id, task_type, orientation, template_id?, highlight_id?, bgm_paths?, time_splice?, force?}`; `bgm_paths` accepts up to two absolute paths, `time_splice` is only for full-match templates with time-range splicing enabled, and the task is idempotent |
| GET | `/videos/tasks?session_id=` | Active profile task list with progress, status and errors |
| GET | `/videos/tasks/{id}` | One task |
| POST | `/videos/tasks/{id}/retry` | Requeue `FAILED`/`CANCELLED`; raw recordings are untouched |
| POST | `/videos/tasks/{id}/cancel` | Request cancellation of a queued/running task |
| GET | `/videos/templates` | Built-in templates plus profile overrides; each item carries `builtin` and `is_override` |
| GET | `/videos/templates/{id}` | Full template configuration and `is_override` |
| PUT | `/videos/templates/{id}` | Store a schema-validated profile configuration; the id may match a built-in template or create a new one |
| DELETE | `/videos/templates/{id}` | Remove the profile configuration; falls back to the built-in template when one exists |
| GET | `/videos/assets?session_id=` | QC-passed output assets |
| GET | `/videos/assets/{id}` | Asset metadata and quality report |
| GET | `/videos/assets/{id}/file` | `FileResponse` output file |
| GET | `/videos/assets/{id}/cover` | Cover PNG |
| DELETE | `/videos/assets/{id}?delete_files=` | Remove the asset record; `delete_files=true` also deletes files under `data/videos` and `data/covers` |
| GET | `/sessions/{id}/playback-plan?template_id=` | Saved speed plan, `stale` flag and template version |
| POST | `/sessions/{id}/playback-plan` | Compute and save a plan from the current template; only `template_id` is accepted |
| PUT | `/sessions/{id}/playback-plan` | Save the full segment list after manual speed/lock edits and recompute output times |

`task_type` is `FULL_MATCH` or `SHORT`; `orientation` is `LANDSCAPE` or `PORTRAIT`.
Full matches are always landscape and default to `battlegrounds_full_replay`; a custom
landscape template saved under Templates can be selected with `template_id`. Portrait is
reserved for highlight shorts. Template configurations validate audio, outro and brand
image paths (absolute and existing) and return `422` with `AUDIO_TRACK_MISSING`,
`OUTRO_ASSET_MISSING` and similar codes; schema failures return
`422 VALIDATION_ERROR`, and a path id that differs from the body `id` returns
`TEMPLATE_ID_MISMATCH`. When `outro.enabled=false`, outro asset paths are not
validated and no outro segment is produced; `outro.mode="none"` remains supported
as no outro. The template `cover` section controls cover generation and style
(title/subtitle overrides, display toggles and colors); with `cover.enabled=false`
no cover is rendered and the asset's `cover_path` stays empty. `DELETE` only removes
the profile configuration, never the
built-in template file, and returns
`{"message": str, "reverted_to_builtin": bool}`. Rendering happens in a temporary
directory and only moves into `data/videos` after ffprobe and EBU R128
(-14 LUFS / -1 dBTP) checks. BGM files are selected in the render request via
`bgm_paths` and are not written to the template; paths are validated the same way
and included in the idempotency key. BGM tracks in `audio.tracks` only provide
volume, fades and ducking parameters.

The template `time_splice` settings (`enabled`, `max_segments`,
`default_gap_mode`, `default_gap_speed`) are exposed by template summaries as
`time_splice_enabled` and related fields. Once enabled, a full-match
`POST /videos/tasks` request must include
`time_splice: {ranges: [{start_ms, end_ms}], gaps?, gap_mode?, gap_speed?}`.
`ranges` holds at least one range to keep at normal speed; overlapping or
adjacent ranges are merged and the merged count must not exceed the template's
`max_segments` (1–16). Ranges must lie within the recording and have `end_ms`
greater than `start_ms`. The current request format uses `gaps` to give every
unmarked gap `{start_ms, end_ms, mode: "FAST_FORWARD" | "REMOVE", speed?}`.
List every gap derived from `ranges` in source order, including the interval
before the first kept range, the intervals between kept ranges and the interval
from the last kept range to the end of the recording. A fast-forwarded gap's
`speed` is within 1.1–8.0; when omitted it falls back to top-level `gap_speed`
and then the template's `default_gap_speed`. `REMOVE` gaps do not need a speed.
Legacy requests without `gaps` remain supported: every gap uses top-level
`gap_mode` / `gap_speed`, falling back to the template defaults. If `gaps`
boundaries, order or count do not match the kept ranges one for one, the API
returns `TIME_SPLICE_GAP_INVALID`. Highlight shorts cannot use
time-range splicing. A missing selection returns `TIME_SPLICE_REQUIRED`, a
selection sent while the template has it disabled returns
`TIME_SPLICE_DISABLED`, and a short with a selection returns
`TIME_SPLICE_NOT_SUPPORTED`; invalid ranges or speeds return
`TIME_SPLICE_RANGE_INVALID` / `TIME_SPLICE_SPEED_INVALID`. The selection and
generated plan are stored with the task and included in the idempotency key;
raw recordings remain read-only.

Deleting an asset keeps the file by default and only removes the `VideoAsset` row.
With `delete_files=true` only files under `data/videos` and `data/covers` are removed;
files on other paths are kept and reported one by one in `file_errors`. The response is
`{"message": str, "files_deleted": int, "file_errors": [str]}`.

The speed plan is derived exclusively from the template `speed` policy: `POST`
accepts no per-request strategy or target overrides, and `PUT` only lets callers
change per-segment speed and lock. Boundaries, segment types and protection flags
are immutable; out-of-range speeds return `422 PLAYBACK_SEGMENT_INVALID`. The plan
`strategy` is `CONTENT_FIRST` / `TARGET_DURATION` for segmented speed or
`UNIFORM_SPEED` for uniform speed; a uniform plan has one BODY segment and skips
event protection and target solving. When the template changes, `GET` returns
`stale=true` and the UI must regenerate. Creating a
full-match task reuses the saved plan (computing and saving one if absent); plan
content, template configuration and BGM paths are all part of the idempotency key,
so a template edit or speed change creates a new task. The video library exposes an
explicit Re-render action that sends `force=true`, creates a new task and keeps the
old video. When the target cannot be met, `reachable=false` and `warnings` report
the estimated duration and reason without deleting any gameplay.

## Recordings

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/recordings` | active profile only |
| GET | `/recordings/{id}` | |
| GET | `/recordings/{id}/file` | `FileResponse`, correct media type, range-friendly |

Only paths inside the configured data root are served. Missing files return a
404 envelope, not a directory listing.

## Capture agent

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/agent/status` | running, state, process detection, OBS block, log_source block, tools block (resolved ffmpeg/ffprobe paths plus a `missing` list) |
| POST | `/agent/start` | 409 when the agent is disabled by configuration |
| POST | `/agent/stop` | stops the loop; active session is finalized |
| POST | `/agent/rescan` | invalidates the log-folder cache |
| GET | `/agent/log-sources` | current selection plus ranked candidates |
| POST | `/agent/log-sources/validate` | `{path}` → exists/has_power_log/message |
| PUT | `/agent/obs/password` | `{password}` stored with DPAPI; blank clears; value is never returned |
| POST | `/agent/obs/test` | real connection test; mock reports `mock: true` |

Agent states: `DISABLED`, `STARTING`, `WAITING_FOR_PROFILE`, `WAITING_FOR_GAME`,
`GAME_DETECTED`, `RECORDING`, `FINALIZING`, `ERROR`, `STOPPED`.
Log statuses: `UNKNOWN`, `OK`, `MISSING`, `NOT_CONFIGURED`, `READ_ERROR`,
`ROTATED`.

## WebSocket

`ws://127.0.0.1:8787/api/v1/ws`

On connect the server sends:

```json
{"type": "ws.ready", "payload": {"recent": [], "agent_state": "WAITING_FOR_GAME"}}
```

It then forwards events as `{id, type, payload, ts}`. Every 20 seconds of silence
it sends `{"type": "ws.ping"}`; clients ignore pings. Event types:
`agent.started`, `agent.stopped`, `session.started`, `session.ended`,
`recording.started`, `recording.failed`, `recording.verified`, `log.rotated`, `config.updated`,
`profile.activated`, `profile.deleted`.

The socket is a notification channel, not a source of truth. After a reconnect,
clients must refetch REST state. The bus drops events for slow consumers rather
than blocking the capture loop.

## Limits

- Request bodies are small JSON documents; no file uploads in Phase 0–2.
- Recording files are streamed from disk, never buffered into memory.
- The API trusts only its own profile scope; there is no multi-user auth because
  it is bound to `127.0.0.1`. Do not expose it on a LAN interface.
