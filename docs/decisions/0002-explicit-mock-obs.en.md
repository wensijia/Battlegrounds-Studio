> [中文](0002-explicit-mock-obs.md) · **English**

# ADR 0002 — Mock OBS is explicit, never a silent fallback

- Status: accepted
- Date: 2026-12-10
- Deciders: implementation

## Context

Developers and reviewers often run the app without OBS Studio. If the recorder
silently substituted synthetic footage when OBS was unavailable, a session could
look successful while containing no real gameplay. That would corrupt the
library and make every later analysis meaningless.

## Decision

OBS behaviour is selected by `BGS_OBS__MODE`:

- `auto` (default): attempt a real obs-websocket connection. On failure the
  recording is marked `UNAVAILABLE`/`FAILED` with an error message. No synthetic
  file is created.
- `real`: same as `auto` but never considers mock.
- `mock`: explicitly use `MockObsClient`, which renders a playable testsrc clip
  after "stop". The UI and `recording.source` show `MOCK`.

The agent never changes mode on its own. Mock recordings are real MP4 files
under `data/recordings/<session_id>/`, so the rest of the pipeline can be tested.

## Consequences

- A demo without OBS requires a deliberate flag and is visibly labelled.
- Reviewers can trust `source=OBS`; a missing OBS produces a failure, not fake
  evidence.
- The UI needs a mock badge and the settings page must explain the mode.
- Future adapters (other capture backends) must follow the same rule: explicit
  selection, explicit provenance.
