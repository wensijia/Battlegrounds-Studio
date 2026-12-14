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
  "capture_post_game_max_wait_seconds": 60,
  "capture_log_dir": null,
  "privacy_keep_raw_lines": false,
  "ui_theme": "dark"
}
```

`capture_log_dir` must be an absolute existing directory; otherwise the API
returns 400 `PATH_OUTSIDE_DATA_ROOT` (the code is reused for external-path
validation). Changing it triggers a log-source rescan and a `config.updated`
event.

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

Sessions from another profile return 404, never another profile's data.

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
| POST | `/videos/tasks` | `{session_id, task_type, orientation, template_id?, highlight_id?, bgm_paths?, force?}`; `bgm_paths` accepts up to two absolute paths and the task is idempotent |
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
`TEMPLATE_ID_MISMATCH`. `DELETE` only removes the profile configuration, never the
built-in template file, and returns
`{"message": str, "reverted_to_builtin": bool}`. Rendering happens in a temporary
directory and only moves into `data/videos` after ffprobe and EBU R128
(-14 LUFS / -1 dBTP) checks. BGM files are selected in the render request via
`bgm_paths` and are not written to the template; paths are validated the same way
and included in the idempotency key. BGM tracks in `audio.tracks` only provide
volume, fades and ducking parameters.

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
| GET | `/agent/status` | running, state, process detection, OBS block, log_source block |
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
`recording.started`, `recording.failed`, `log.rotated`, `config.updated`,
`profile.activated`, `profile.deleted`.

The socket is a notification channel, not a source of truth. After a reconnect,
clients must refetch REST state. The bus drops events for slow consumers rather
than blocking the capture loop.

## Limits

- Request bodies are small JSON documents; no file uploads in Phase 0–2.
- Recording files are streamed from disk, never buffered into memory.
- The API trusts only its own profile scope; there is no multi-user auth because
  it is bound to `127.0.0.1`. Do not expose it on a LAN interface.
