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

1. `CaptureAgent` creates a `game_session` row and a pending `recording` on
   `GAME_STARTED`. Hero selection is not captured in log mode.
2. The first live, non-snapshot `MINION_PURCHASED` calls
   `Recorder.start(session_id)`, which loads the OBS password from DPAPI (secret
   name `obs.websocket_password`), connects, verifies the expected scene, and
   calls `StartRecord`. Process fallback without logs still starts immediately.
3. The `recording` row switches to `status=RECORDING` and stores the boundary;
   analysis timelines ignore events before that boundary because they have no
   picture.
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
  fade to black. Every duration comes from the template.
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
- **Uniform speed**: the built-in template enables uniform speed by default
  (`speed.uniform.enabled=true`, 2.0x). Template fields `speed.uniform.enabled` and
  `speed.uniform.speed` are mutually exclusive with segmented speed. When enabled,
  the game body becomes one BODY segment played at a constant speed. Event types
  and target-duration solving are ignored and no footage is removed; opening,
  interaction and outro durations stay the same. Game audio still uses the same
  atempo chain and ducking/muting rules, while BGM follows the output timeline.
- **Body**: the complete recording, segmented but never trimmed away. Recruit
  phases, opponent turns and result screens stay; only per-segment trimming,
  scaling, padding, speed, frame rate and encoding change. Source/output ranges and
  the mapping are stored in `timeline_json`; manual speed edits, 1.0x locks and
  re-renders are supported. Raw recordings stay read-only.
- **HUD**: low-presence nickname, date, match number and brand watermark (top-right,
  0.5 opacity by default), fully disableable.
- **Audio**: independent tracks (game audio, BGM A, BGM B, reserved AI voice) with
  per-track volume, start/end and fades. Overlapping BGM tracks provide switching;
  `sidechaincompress` ducks the BGM from the game audio. BGM files are not selected
  in templates: they are passed as `bgm_paths` when starting a render, while the
  template only keeps track parameters. AI voice and BGM are off by default. If every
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
  evidence note.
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
locks, and Templates holds the mutually exclusive segmented/uniform switches,
target duration or uniform speed, strategy and default speeds. Phase 4 does not
include LLM commentary or TTS.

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
