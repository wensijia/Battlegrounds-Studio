> [中文](08-security.md) · **English**

# 08 — Security and Privacy

## Non-negotiable rules

1. No injection, hooking, memory reading, or automation of the Hearthstone
   process. Only passive file reads and OBS screen recording.
2. Never store credentials, cookies or tokens in plaintext. Use the OS secret
   store.
3. Every business record is scoped to a profile.
4. Nothing is published without an explicit human approval record.
5. Do not log secrets, raw tokens, or full Authorization headers.

## Threat model

The application is a single-user local tool bound to `127.0.0.1`. The primary
risks are:

- another local process calling the API or reading the database;
- a malicious or corrupted log line causing parser crashes or path traversal;
- secrets leaking through logs, error pages or the frontend;
- accidental publication of one profile's data under another profile.

The API is **not** designed for LAN or internet exposure. Do not change the
default host to `0.0.0.0`; there is no authentication layer.

## Secrets (DPAPI)

`app/core/security.py` stores secrets with Windows DPAPI (`CryptProtectData` /
`CryptUnprotectData`) through `ctypes`, with additional entropy
`b"BattlegroundsStudio/v1"`. The encrypted JSON map lives at
`<data_root>/secrets/secrets.dat`. Only the Windows user who encrypted a value can
decrypt it.

- OBS password secret name: `obs.websocket_password`.
- The password is read only when connecting; it is never returned by the API.
- `MemorySecretStore` is used only in tests and never persists anything.
- `secrets.dat` must never be committed or copied into a release archive.
- Losing the Windows user profile or the DPAPI master key means the OBS password
  must be re-entered; this is expected, not a bug.

## Path safety

- `validate_external_directory()` requires an absolute, existing directory for a
  manual log override.
- File serving resolves the requested path and requires it to stay inside the
  configured data root (`Path.resolve()` + `is_relative_to`).
- Profile directory names must match `^[A-Za-z0-9_-]{1,64}$`.
- Deleting a session or a rendered asset only removes database rows by default
  (soft delete). Only an explicit `delete_files=true` removes files this app
  generated under `data/videos` and `data/covers`; files on other paths are
  always kept and reported one by one in `file_errors`.
- `GET /system/browse` is the read-only directory listing used by the local file
  picker: it returns names, paths and sizes only, never file contents, writes
  nothing, and the API binds to 127.0.0.1.
- `GET /system/drives` only enumerates local drive letters with volume label and
  drive kind (`name`, `path`, `label`, `kind`); it reads no file contents and
  writes nothing.
- Recording paths are stored as text for display only; the file endpoint
  re-validates containment every time.

## Logging

`configure_logging()` sends structured logs through a redaction processor that
replaces values of keys matching `password`, `token`, `secret`, `cookie`,
`authorization`, `credential` and `apikey` with `***`. The rotating file log is
`data/logs/app.log` (5 MB × 5). Access logs from uvicorn are separate.

Never add a log statement that formats a request body, an OBS password, a DPAPI
blob, or a raw credential. Log record IDs and error codes instead.

## Profile isolation

- Session, recording and dashboard queries require the active profile.
- Cross-profile IDs return 404, not another profile's object.
- Recordings are stored under the profile that was active at capture time.
- The WebSocket broadcasts events without file paths other than the recording
  path for the current session; clients still refetch scoped REST data.
- `raw_line` storage is opt-in (`privacy_keep_raw_lines=false` by default) because
  logs may contain player names.

## Data at rest

- SQLite is not encrypted. Use Windows disk encryption (BitLocker) if the machine
  is shared.
- Recordings are plain MP4 files. They are user data and must not be deleted by
  cleanup jobs without confirmation.
- Backups are explicit copies under `data/backups`; automated cloud upload is not
  implemented.

## Frontend

- The bundled SPA has a Content-Security-Policy that allows connections, media and
  images only from the local API origin (`http://127.0.0.1:8787`).
- No third-party scripts, fonts or analytics are loaded.
- The UI never stores credentials; it has no password input in Phase 0–2.
- Error messages are displayed from the API envelope; the client does not render
  raw HTML from responses.

## Reporting a vulnerability

Do not open a public issue with exploit details. Contact the repository owner
privately with reproduction steps. There is no bounty program.

## Known limitations

- Any process running as the same Windows user can call the local API.
- DPAPI protects secrets from other users, not from malware running as the same
  user.
- The app does not verify OBS plugin integrity or log file checksums.
- No antivirus/EDR integration; a strict EDR may flag process enumeration.
