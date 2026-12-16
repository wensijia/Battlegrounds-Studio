> [中文](06-video-pipeline.md) · **English**

# 06 — Video Pipeline

## What exists now

| Capability | Status | Implementation |
| --- | --- | --- |
| Start/stop OBS recording | Implemented | `app/agent/obs.py` (obs-websocket 5.x) |
| Connection test and error reporting | Implemented | `Recorder.test_connection()`, `ObsWebSocketClient` |
| Mock recording for development | Implemented, explicit only | `BGS_OBS__MODE=mock`, `MockObsClient` |
| Probe recording metadata | Implemented | `app/agent/media.py:probe_video` via ffprobe |
| Link recording to session | Implemented | `recording.session_id` unique, UI players |
| FFmpeg highlight/full-match rendering | Implemented | `app/video/ffmpeg.py` |
| Manual time-range splicing | Implemented | `app/video/time_splice.py`, `TimeSpliceDialog` |
| Timeline JSON authoring | Implemented | `app/video/timeline.py`, `templates.py` |
| Thumbnails/covers | Implemented | `app/video/cover.py` |
| QC / task queue | Implemented | `app/video/qc.py`, `service.py` |
| LLM commentary / TTS | **Not implemented** | Later phase |

Do not describe rendered videos, highlight detection, or voice-over as working.

## Recording flow

1. `CaptureAgent` creates a `game_session` row and a pending `recording` on
   `GAME_STARTED`. Hero selection is not captured in log mode.
2. The first live, non-snapshot `MINION_PURCHASED` calls
   `Recorder.start(session_id)`, which loads the OBS password from DPAPI (secret
   name `obs.websocket_password`), connects and verifies the expected scene. It
   queries `GetRecordStatus` first: when `outputActive` is already true (an
   unclean previous stop or a manual OBS recording) that output is adopted and
   its file is collected by the same `StopRecord`; otherwise `StartRecord` runs.
   A rejected `StartRecord` or a dead connection rebuilds the OBS client and
   retries (`BGS_OBS__START_ATTEMPTS`, 3 by default, with
   `BGS_OBS__START_RETRY_SECONDS`×n backoff). Process fallback without logs
   still starts immediately.
3. The `recording` row switches to `status=RECORDING` and stores the boundary;
   analysis timelines ignore events before that boundary because they have no
   picture.
4. `GAME_ENDED` marks the start of the result animation; the recorder
   automatically calls `Recorder.stop()` after
   `capture_post_game_delay_seconds` (default 3 s, configurable 0.5–30 s) instead
   of waiting for `LoadingScreen.log` or a player click. Process exit / log
   rotation still stop directly. OBS returns the output path in the `StopRecord`
   response.
5. `probe_finalized()` polls ffprobe (`app/agent/media.py`) and only accepts a
   finalized file: playable, with a size that is unchanged between two polls.
   The window is `ObsSettings.finalize_timeout_seconds` (60 seconds by default)
   and the failure reason is preserved (ffprobe missing, exit code, missing
   file, size still changing).
6. On success, duration, size, codec, resolution and fps are stored, the row
   becomes `COMPLETED`, the session's `recording_status` is updated and
   `session.ended` is published.
7. When the file exists but cannot be verified yet, the row is marked `PENDING`
   with a `PENDING_VERIFICATION: ...` message. The capture agent retries in the
   background with a 15×n second backoff (up to `VERIFY_MAX_ATTEMPTS` rounds),
   fills in the metadata and flips the row to `COMPLETED`; only exhausted
   retries mark it `FAILED` while keeping the reason. Startup runs the same
   sweep, which heals records mis-judged by earlier versions. When a verified
   recording is a first place, `analysis_auto_first_place` triggers one
   `AUTO_FIRST_PLACE` analysis by queueing the session, matching the normal
   finish path.

### Auto-analysis queue

Automatic analysis does not run inline in the capture loop: `CaptureAgent` owns
a single-worker `asyncio.Queue`, so finishing a session or verifying a recording
only enqueues the session, de-duplicated by `session_id`. The database remains
the source of truth: at startup the agent re-enqueues the most recent
`ANALYSIS_RECOVERY_LIMIT` (3) sessions that have a completed recording, a first
place and `analysis_status=PENDING`, so a crash or restart cannot lose a pending
analysis. The next game's recording is no longer delayed by the previous game's
analysis, and the same input is never analyzed twice.

If OBS is unavailable, the recording becomes `UNAVAILABLE` or `FAILED` with an
error message; the session still closes. A failed recording never blocks the next
game.

## External tool resolution

`app/core/tooling.py:resolve_tool` resolves `ffmpeg`/`ffprobe` from
`BGS_FFMPEG_PATH` / `BGS_FFPROBE_PATH` first, then `PATH`, then well-known
WinGet, Chocolatey, Scoop and `Program Files` locations. Successful lookups are
cached; failures are retried so a later install is picked up without a restart.
Startup logs `tooling_ready` or `tooling_missing`, and the API and video pipeline
share the same resolution so recording cannot succeed while probing fails.

## OBS adapter details

- Protocol: obs-websocket 5.x over `ws://host:port` (default `4455`).
- Authentication: SHA-256 challenge response; the password is never logged.
- Timeouts: connect 3 s, request 8 s, stop 20 s, finalize probe 60 s
  (configurable in `ObsSettings`).
- Request IDs are correlated through futures; a disconnect rejects pending
  requests instead of hanging.
- `mode=auto` tries a real connection and reports `disconnected` on failure. It
  **never** silently switches to mock recordings.
- `mode=mock` is opt-in and visibly labelled `MOCK` in the UI and in
  `recording.source`.
- `mode=real` never creates a mock file.

The adapter is a seam: a future OBS version can be added without changing the
agent or the API.

## Mock recorder

`MockObsClient` uses FFmpeg to render a short `testsrc2` clip (1280×720, H.264,
30 fps) when a recording stops. It exists so the full session → recording → UI
path can be exercised on machines without OBS. Mock files are real, playable MP4s
and are stored under `data/recordings/<session_id>/`.

Mock mode is not a fallback. It is selected only by configuration, and the UI
shows a `MOCK` badge so a demo can never be mistaken for a real capture.

## Video rendering (Phase 4, templated)

- **Default template**: `battlegrounds_full_replay`. Durations, colours, fonts,
  audio tracks and encoder settings live in
  `services/local-api/templates/battlegrounds_full_replay.json`; nothing is
  hard-coded in FFmpeg commands or business code. A profile can store a validated
  override through `PUT /api/v1/videos/templates/{id}`. The in-app Templates page
  creates, edits and deletes profile templates, and the full-match action lets you
  pick one; the built-in template stays the default.
- **Structure**: opening (4.5s default) → speed-ramped body (fixed camera,
  full-screen 16:9, native game UI) → call to action (1.5s default) → outro
  (5.5s default: project-generated brand card or a user-supplied image/video) →
  fade to black. Every duration comes from the template; `outro.enabled` controls
  whether the outro is generated. When disabled, no outro segment is produced,
  the output does not get longer, and outro assets are not validated.
- **Opening and call to action**: Pillow composites configurable text (font, size,
  colour, thick outline, shadow, line/letter spacing, opacity, position) over a game
  frame; the text layer fades with FFmpeg's alpha `fade`, so the background stays.
  Brand images are optional. The default pink is `#FF7AC8`.
- **Speed Planning Engine**: Phase 3 events are turned into contiguous segments
  (key recruit 1.0x, normal recruit 2.0x, long thinking 3.0x, no-op waiting 5.0x,
  combats and the final fight fixed at 1.0x, combat result 1.0–1.5x). Purchases,
  sells, rerolls, triples, reward candidates, combats and the game end are protected
  with configurable context before/after; only `DIRECT/OBSERVED` events justify
  protection, `INFERRED` is auxiliary and `UNKNOWN` is not treated as fact. The
  target-duration strategy only adjusts unprotected segments and never deletes
  footage; when it cannot reach the target it reports the estimated length and
  reason.
- **Manual time-range splicing**: template `time_splice.enabled=true` is mutually
  exclusive with the automatic speed policies above. The same configuration
  provides `max_segments` (default 8, range 1–16), `default_gap_mode`
  (`FAST_FORWARD` / `REMOVE`, default `FAST_FORWARD`) and `default_gap_speed`
  (default 2.0, range 1.1–8.0). Before triggering a full-match render, mark
  multiple ranges on the session footage timeline (start and end times can be
  entered manually; overlapping or adjacent ranges merge). Kept ranges render at
  normal speed; every unmarked gap (before the first range, between ranges and
  after the last range) independently chooses fast-forward or removal, and each
  fast-forwarded gap can have its own speed within 1.1–8.0. Initial values come
  from the template's `default_gap_mode` / `default_gap_speed`. The selection
  dialog supports selecting multiple gaps and applying one policy at once.
  Adding or removing kept ranges preserves a split gap's policy; a merged gap
  keeps its policy only when every covered gap agreed, otherwise it falls back
  to the template defaults. Opening, interaction and outro still follow the
  template. Enabled templates do not use an automatic speed plan for rendering,
  only support full matches, and
  never modify the raw recording. The ranges and request parameters are stored
  with the task; changing the selection or template creates a new render task.
- **Uniform speed**: the built-in template enables uniform speed by default
  (`speed.uniform.enabled=true`, 2.0x). Template fields `speed.uniform.enabled` and
  `speed.uniform.speed` are mutually exclusive with segmented speed. When enabled,
  the game body becomes one BODY segment played at a constant speed. Event types
  and target-duration solving are ignored and no footage is removed; opening,
  interaction and outro durations stay the same. Game audio still uses the same
  atempo chain and ducking/muting rules, while BGM follows the output timeline.
- **Body**: without time-range splicing, the complete recording is segmented but
  never trimmed away. Recruit phases, opponent turns and result screens stay;
  only per-segment trimming, scaling, padding, speed, frame rate and encoding
  change. With time-range splicing only the marked kept ranges and accelerated
  gaps are included; `REMOVE` gaps never enter the body. Source/output ranges and
  the mapping are stored in `timeline_json`; manual speed edits, 1.0x locks,
  range selection and re-renders are supported. Raw recordings stay read-only.
- **HUD**: low-presence nickname, date, match number and brand watermark (top-right,
  0.5 opacity by default), fully disableable.
- **Audio**: independent tracks (game audio, BGM A, BGM B, reserved AI voice) with
  per-track volume, start/end and fades. Overlapping BGM tracks provide switching;
  `sidechaincompress` ducks the BGM from the game audio. BGM files are not selected
  in templates: they are passed as `bgm_paths` when starting a render, while the
  template only keeps track parameters. The UI fills those paths through a read-only
  local folder picker backed by `GET /system/browse`, so no file dialog plugin is
  required. AI voice and BGM are off by default. If every
  track is disabled, the output keeps a silent AAC track and skips `loudnorm`; QC
  records expected silence instead of failing loudness checks.
  Game audio uses the same atempo
  chain as the video segments (pitch preserved) and the same concat; from 3x it is
  ducked by 6 dB and from 5x muted (configurable). BGM follows the output timeline
  and never changes speed. AAC defaults to 256 kbps: at 192 kbps, dense game
  effects suffer enough quantisation error that the encoded true peak rises
  noticeably above the pre-encode signal.
- **Loudness**: an audio-only measurement pass feeds `loudnorm` linear mode to reach
  -14 LUFS with true peak at or below -1 dBTP. LRA is a reference only. `loudnorm`
  is followed by `alimiter` (ceiling 1.5 dB below the target true peak,
  `level=false`) to absorb the peak overshoot added by AAC encoding and resampling;
  without it a rendered file can exceed the true-peak check.
- **Output**: MP4 / H.264 / 30fps; `h264_nvenc` is preferred and automatically falls
  back to `libx264` when probing or encoding fails. Bitrate scales with height (10
  Mbps target, 12 Mbps cap at 1080p). Resolution follows the source; a 720p or 360p
  recording is never passed off as 1080p unless `allow_upscale` is enabled.
- **Subtitles**: highlight shorts keep ASS event cues; the full-replay template adds
  no event subtitles so the game screen stays unobstructed.
- **Covers**: Pillow renders a PNG cover with title, hero, rank, duration and an
  evidence note. The template `cover` section controls cover generation and style:
  with `cover.enabled=false` no cover is rendered and `video_asset.cover_path` stays
  empty. Title/subtitle overrides, evidence text, brand badge/text, display toggles,
  and background, accent, title, body and footer colors are configurable. Templates
  without a `cover` section default to an enabled cover.
- **Tasks**: `video_task` persists the template id, template config hash, idempotency
  key, progress, retry, cancellation and errors. Template or plan changes create a
  new task; the video library can explicitly Re-render while keeping the old video.
  Renders go to `data/run/render/<task_id>` and only
  `os.replace` into `data/videos` after ffprobe and EBU R128 checks. Filter graphs
  longer than 16,000 characters are written to `filter_complex.txt` and passed via
  `-filter_complex_script` to stay under the 32,767-character Windows command-line
  limit; the loudness measurement graph follows the same rule.
- **QC**: duration, resolution, video stream, audio stream, sample rate, AAC, size,
  frame rate, integrated loudness and true peak; stored in
  `video_asset.quality_report_json` as `PASS`/`WARN`/`FAIL`.
- **Silence detection**: frame-level silence detection is not implemented. The
  speed engine infers thinking/waiting from gaps between key events (12s/30s
  thresholds, configurable), which is a heuristic rather than fact detection.
  Suggested cuts can arrive later as a reviewable list without deleting content.

Generate a full match from session details or a highlight short from an analysis
segment; portrait remains available for highlight shorts only. The analysis page
offers a speed timeline with the active plan mode, per-segment speed and 1.0x
locks. For templates with time-range splicing enabled, triggering a full match
first opens a range-selection dialog on the session footage to mark kept ranges
and choose fast-forward or removal for gaps. The same entry point is used from
session details and from a video-library re-render. Templates holds the mutually
exclusive segmented/uniform switches and the time-range splicing switch with its
default gap action, speed and maximum segment count, plus target duration or
uniform speed, strategy and per-stage default speeds. Phase 4 does not include
LLM commentary or TTS.

## Storage layout

```text
data/
├── recordings/<session_id>/...     raw OBS or mock captures (preserved)
├── videos/                         generated full-match/short videos
├── covers/, thumbnails/            generated artwork
├── logs/                           application logs
├── profiles/<profile_id>/          per-profile workspace
├── backups/                        explicit user backups
├── secrets/                        DPAPI secret blob (never commit)
└── run/                            pid files and runtime scratch
```
