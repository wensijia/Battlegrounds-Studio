> [中文](10-deployment.md) · **English**

# 10 — Deployment and Operations

## Supported environment

- Windows 11 (x64). Windows 10 may work but is not validated.
- Python 3.12+ (3.13 tested).
- Node.js 20 LTS and pnpm 9.
- FFmpeg and ffprobe on `PATH` (needed for mock recording and metadata).
- OBS Studio 28+ with obs-websocket 5.x for real recording (optional for UI work).
- Rust + cargo only when building the native Tauri shell.

## First-time setup

```powershell
# from the repository root
.\scripts\check-env.ps1      # read-only diagnostics
.\scripts\setup.ps1          # venv, pip install -e, pnpm install
.\scripts\dev-start.ps1      # API + Vite, opens the browser
```

`setup.ps1` is idempotent: it reuses `.venv` and installed packages.

## Daily development

```powershell
.\scripts\dev-start.ps1 -MockObs   # no OBS required
.\scripts\dev-stop.ps1
```

- UI: `http://127.0.0.1:1420` (Vite dev server, proxies `/api`).
- API: `http://127.0.0.1:8787`, docs at `/docs`.
- Logs: `data\logs\dev-api.*.log`, `data\logs\dev-web.*.log`.
- Process IDs: `data\run\dev-processes.json` (removed by `dev-stop`).

Run only the API with `.\scripts\dev-api.ps1` or `pnpm dev:api`.

## Production-style local run

Build the UI once, then start FastAPI; it serves the SPA at `/`:

```powershell
pnpm --dir apps\desktop build
$env:BGS_ENV = "prod"
.\scripts\dev-api.ps1 -Port 8787
```

Open `http://127.0.0.1:8787`. In production mode the data root defaults to
`%LOCALAPPDATA%\BattlegroundsStudio`; override with `BGS_DATA_ROOT`.

## Tauri shell

The scaffold lives in `apps/desktop/src-tauri`. On a machine with Rust:

```powershell
pnpm --dir apps\desktop tauri dev
pnpm --dir apps\desktop tauri build
```

`beforeBuildCommand` runs the Vite build; `frontendDist` points at `../dist`.
The shell is a window around the same SPA; the API still runs as a separate local
process. Installing Rust and validating the bundle is an open task on this
machine (cargo is not installed).

## Configuration reference

Environment variables use the `BGS_` prefix; nested settings use `__`.

| Variable | Default | Notes |
| --- | --- | --- |
| `BGS_ENV` | `dev` | `dev`, `test`, `prod`; controls default data root |
| `BGS_HOST`, `BGS_PORT` | `127.0.0.1`, `8787` | Do not bind to LAN |
| `BGS_DATA_ROOT` | `data` (dev) / `%LOCALAPPDATA%\BattlegroundsStudio` (prod) | All user data |
| `BGS_DATABASE_URL` | SQLite under data root | Override for tests |
| `BGS_AUTO_MIGRATE` | `true` | Run Alembic at startup |
| `BGS_SERVE_FRONTEND` | `true` | Serve `apps/desktop/dist` when present |
| `BGS_LOG_LEVEL`, `BGS_LOG_JSON` | `INFO`, `false` | Structured logging |
| `BGS_OBS__MODE` | `auto` | `auto`, `real`, `mock` |
| `BGS_OBS__HOST`, `BGS_OBS__PORT` | `127.0.0.1`, `4455` | obs-websocket endpoint |
| `BGS_OBS__PASSWORD_SECRET` | `obs.websocket_password` | DPAPI secret name |
| `BGS_OBS__SCENE_NAME` | unset | Optional scene assertion |
| `BGS_OBS__CONNECT_TIMEOUT_SECONDS` | `3` | |
| `BGS_OBS__REQUEST_TIMEOUT_SECONDS` | `8` | |
| `BGS_OBS__STOP_TIMEOUT_SECONDS` | `20` | Seconds to wait for the `StopRecord` response |
| `BGS_OBS__FINALIZE_TIMEOUT_SECONDS` | `60` | Seconds to wait until OBS finishes the file and ffprobe can read it |
| `BGS_OBS__START_ATTEMPTS` | `3` | Max `StartRecord` attempts; each retry uses a fresh connection |
| `BGS_OBS__START_RETRY_SECONDS` | `2` | Backoff base per retry in seconds (grows linearly) |
| `BGS_FFMPEG_PATH`, `BGS_FFPROBE_PATH` | unset | Pin the executables; wins over PATH and well-known locations |
| `BGS_AGENT__ENABLED` | `true` | Start capture loop with API |
| `BGS_AGENT__PROCESS_NAMES` | `["Hearthstone.exe","Hearthstone"]` | JSON list |
| `BGS_AGENT__LOG_DIR` | unset | Manual log folder override |
| `BGS_AGENT__KEEP_RAW_LINES` | `true` | Privacy-sensitive; prefer `false` |
| `BGS_AGENT__PROCESS_FALLBACK_ENABLED` | `true` | Record without logs |
| `BGS_AGENT__FALLBACK_START_SECONDS` | `20` | Delay before fallback |
| `BGS_AGENT__CATCHUP_MAX_BYTES` | 8 MB | Max bytes per log poll |

Runtime settings edited in the UI are stored in `system_config` and take
precedence over these environment defaults.

## OBS setup

1. Install OBS Studio 28+ and the bundled obs-websocket 5.x server.
2. Enable the WebSocket server in OBS (Tools → WebSocket Server Settings), set a
   password, keep port `4455`.
3. Store the password as the DPAPI secret named `obs.websocket_password`
   (future settings UI; for now use the secret store helper or set it through the
   app's OBS test flow once password entry is added).
4. In the UI, Settings → OBS connection → Test connection must report connected.
5. Set `BGS_OBS__MODE=real` (or `auto`) for real recordings.

`auto` never falls back to mock. If OBS is missing, recordings are marked
`UNAVAILABLE`; use `mock` explicitly for demos.

## Data layout

```text
data/
├── battlegrounds.db       SQLite database
├── logs/                  rotating application logs
├── recordings/            raw captures (preserved)
├── videos/                generated videos
├── covers/, thumbnails/   generated artwork
├── profiles/              per-profile workspace
├── backups/               explicit backups
├── secrets/               DPAPI secrets (never commit)
└── run/                   pid files
```

## Migrations

The API runs `alembic upgrade head` on startup when `BGS_AUTO_MIGRATE=true`.
Manual upgrade from `services/local-api`:

```powershell
..\..\.venv\Scripts\python -m alembic upgrade head
..\..\.venv\Scripts\python -m alembic current
```

Back up `data\battlegrounds.db` before a manual migration on real user data.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| UI shows "API unreachable" | API on 8787? `data\logs\app.log`, `dev-api.err.log` |
| Port 8787/1420 busy | `.\scripts\dev-stop.ps1` then restart |
| Power.log missing | Settings → Rediscover; validate the folder; check Hearthstone `log.config` |
| Agent stuck in GAME DETECTED | A game may be running without a log source; check `/agent/status` |
| OBS not connected | OBS running, websocket enabled, password secret correct, port 4455 |
| Recording FAILED | `recording.error_message` and `dev-api.err.log`; ffprobe present? |
| Tauri build fails | Rust installed? `cargo --version`; WebView2 present |

## Shutdown and recovery

`dev-stop.ps1` terminates the process trees and releases ports. The API's
lifespan also stops the agent on Ctrl+C. On the next start, recovery marks any
session/recording left open as `INTERRUPTED` with `stop_reason=AGENT_RESTART`; no
stale `RECORDING` state survives.

## Uninstall

Stop the app, then remove the repository and the data root
(`%LOCALAPPDATA%\BattlegroundsStudio` in production). Do not delete a user's data
root silently; keep recordings unless the user confirms.
