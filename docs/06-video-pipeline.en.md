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
| Timeline JSON authoring | Implemented | `app/video/timeline.py`, `templates.py` |
| Thumbnails/covers | Implemented | `app/video/cover.py` |
| QC / task queue | Implemented | `app/video/qc.py`, `service.py` |
| LLM commentary / TTS | **Not implemented** | Later phase |

Do not describe rendered videos, highlight detection, or voice-over as working.

## Recording flow

1. `CaptureAgent` creates a `game_session` row.
2. `Recorder.start(session_id)` loads the OBS password from DPAPI (secret name
   `obs.websocket_password`), connects, verifies the expected scene, and calls
   `StartRecord`.
3. A `recording` row is created with `status=RECORDING` and the OBS source path
   once known.
4. `GAME_ENDED` (or process exit / log rotation) triggers
   `Recorder.stop()`; OBS returns the output path in the `StopRecord` response.
5. `probe_video()` reads duration, size, codec, resolution and fps with ffprobe.
6. The row becomes `COMPLETED`; the session's `recording_status` is updated and
   `session.ended` is published.

If OBS is unavailable, the recording becomes `UNAVAILABLE` or `FAILED` with an
error message; the session still closes. A failed recording never blocks the next
game.

## OBS adapter details

- Protocol: obs-websocket 5.x over `ws://host:port` (default `4455`).
- Authentication: SHA-256 challenge response; the password is never logged.
- Timeouts: connect 3 s, request 8 s, stop 20 s (configurable in
  `ObsSettings`).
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

## Video rendering (Phase 4, implemented)

- **Timeline**: `TimelineDocument` stores version, template, orientation, source,
  clips, subtitles and titles. Template version is `phase4-v1`; clip boundaries are
  millisecond-precise and traceable to highlights/events.
- **Templates**: full match (whole recording) and highlight short (candidate context).
  Landscape renders 1920x1080; portrait renders 1080x1920 with a blurred background
  and centered source.
- **Subtitles**: ASS cues generated from key events, clipped to the segment, using
  Microsoft YaHei for Chinese.
- **Audio**: source audio normalized with `loudnorm`; silent AAC is used when the
  source has no audio so every output is playable.
- **Covers**: Pillow renders 1280x720 or 1080x1920 PNG covers with title, hero, rank,
  duration and an evidence note.
- **Tasks**: `video_task` persists idempotency key, progress, retry, cancellation and
  error. A single worker renders; interrupted `RUNNING` tasks recover to `QUEUED`.
- **Safety**: renders go to `data/run/render/<task_id>` and only `os.replace` into
  `data/videos` after ffprobe QC. Raw recordings are never modified.
- **QC**: duration, resolution, video stream, audio stream, size and frame rate; the
  report is stored in `video_asset.quality_report_json` with `PASS`/`WARN`/`FAIL`.

Generate a full match from session details or a highlight short from an analysis
segment; orientation is selectable before rendering. Phase 4 does not include a
timeline editor, LLM commentary, or TTS.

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
