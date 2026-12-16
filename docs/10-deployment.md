> **中文** · [English](10-deployment.en.md)

# 10 — 部署与运维

## 支持的环境

- Windows 11（x64）。Windows 10 可能可用，但未经验证。
- Python 3.12+（已在 3.13 上测试）。
- Node.js 20 LTS 和 pnpm 9。
- `PATH` 中有 FFmpeg 和 ffprobe（模拟录像和元数据需要）。
- OBS Studio 28+ 及 obs-websocket 5.x 用于真实录像（UI 开发可选）。
- 仅在构建原生 Tauri 外壳时需要 Rust + cargo。

## 首次设置

```powershell
# from the repository root
.\scripts\check-env.ps1      # read-only diagnostics
.\scripts\setup.ps1          # venv, pip install -e, pnpm install
.\scripts\dev-start.ps1      # API + Vite, opens the browser
```

`setup.ps1` 是幂等的：它会复用 `.venv` 和已安装的包。

## 日常开发

```powershell
.\scripts\dev-start.ps1 -MockObs   # no OBS required
.\scripts\dev-stop.ps1
```

- UI：`http://127.0.0.1:1420`（Vite 开发服务器，代理 `/api`）。
- API：`http://127.0.0.1:8787`，文档位于 `/docs`。
- 日志：`data\logs\dev-api.*.log`、`data\logs\dev-web.*.log`。
- 进程 ID：`data\run\dev-processes.json`（由 `dev-stop` 删除）。

只运行 API：`.\scripts\dev-api.ps1` 或 `pnpm dev:api`。

## 生产风格的本地运行

先构建一次 UI，然后启动 FastAPI；它会在 `/` 提供 SPA：

```powershell
pnpm --dir apps\desktop build
$env:BGS_ENV = "prod"
.\scripts\dev-api.ps1 -Port 8787
```

打开 `http://127.0.0.1:8787`。在生产模式下，数据根目录默认为
`%LOCALAPPDATA%\BattlegroundsStudio`；可通过 `BGS_DATA_ROOT` 覆盖。

## Tauri 外壳

脚手架位于 `apps/desktop/src-tauri`。在装有 Rust 的机器上：

```powershell
pnpm --dir apps\desktop tauri dev
pnpm --dir apps\desktop tauri build
```

`beforeBuildCommand` 会运行 Vite 构建；`frontendDist` 指向 `../dist`。
外壳是包裹同一 SPA 的窗口；API 仍作为独立的本地进程运行。安装 Rust 并验证
打包产物是此机器上的一项待办任务（尚未安装 cargo）。

## 配置参考

环境变量使用 `BGS_` 前缀；嵌套设置使用 `__`。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `BGS_ENV` | `dev` | `dev`、`test`、`prod`；决定默认数据根目录 |
| `BGS_HOST`、`BGS_PORT` | `127.0.0.1`、`8787` | 不要绑定到局域网 |
| `BGS_DATA_ROOT` | `data`（dev）/ `%LOCALAPPDATA%\BattlegroundsStudio`（prod） | 所有用户数据 |
| `BGS_DATABASE_URL` | 数据根目录下的 SQLite | 测试时覆盖 |
| `BGS_AUTO_MIGRATE` | `true` | 启动时运行 Alembic |
| `BGS_SERVE_FRONTEND` | `true` | 存在时提供 `apps/desktop/dist` |
| `BGS_LOG_LEVEL`、`BGS_LOG_JSON` | `INFO`、`false` | 结构化日志 |
| `BGS_OBS__MODE` | `auto` | `auto`、`real`、`mock` |
| `BGS_OBS__HOST`、`BGS_OBS__PORT` | `127.0.0.1`、`4455` | obs-websocket 端点 |
| `BGS_OBS__PASSWORD_SECRET` | `obs.websocket_password` | DPAPI 密钥名 |
| `BGS_OBS__SCENE_NAME` | 未设置 | 可选的场景校验 |
| `BGS_OBS__CONNECT_TIMEOUT_SECONDS` | `3` | |
| `BGS_OBS__REQUEST_TIMEOUT_SECONDS` | `8` | |
| `BGS_OBS__STOP_TIMEOUT_SECONDS` | `20` | 等待 `StopRecord` 响应的秒数 |
| `BGS_OBS__FINALIZE_TIMEOUT_SECONDS` | `60` | 等待 OBS 写完文件并可被 ffprobe 读取的秒数 |
| `BGS_OBS__START_ATTEMPTS` | `3` | `StartRecord` 被拒时的最大尝试次数（每次重建连接） |
| `BGS_OBS__START_RETRY_SECONDS` | `2` | 每次重试的退避基数（秒，按次数线性增长） |
| `BGS_FFMPEG_PATH`、`BGS_FFPROBE_PATH` | 未设置 | 手动指定可执行文件，优先于 PATH 与常见安装位置 |
| `BGS_AGENT__ENABLED` | `true` | 随 API 启动采集循环 |
| `BGS_AGENT__PROCESS_NAMES` | `["Hearthstone.exe","Hearthstone"]` | JSON 列表 |
| `BGS_AGENT__LOG_DIR` | 未设置 | 手动指定日志文件夹 |
| `BGS_AGENT__KEEP_RAW_LINES` | `true` | 涉及隐私；建议设为 `false` |
| `BGS_AGENT__PROCESS_FALLBACK_ENABLED` | `true` | 无日志时也录像 |
| `BGS_AGENT__FALLBACK_START_SECONDS` | `20` | 回退前延迟 |
| `BGS_AGENT__CATCHUP_MAX_BYTES` | 8 MB | 每次轮询日志的最大字节数 |

在 UI 中编辑的运行时设置存储在 `system_config` 中，并优先于这些环境变量
默认值。

## OBS 设置

1. 安装 OBS Studio 28+ 及其内置的 obs-websocket 5.x 服务器。
2. 在 OBS 中启用 WebSocket 服务器（工具 → WebSocket Server Settings），
   设置密码，保持端口 `4455`。
3. 将密码存储为名为 `obs.websocket_password` 的 DPAPI 密钥（未来的设置
   UI；目前请使用密钥存储辅助工具，或在加入密码输入后通过应用的 OBS 测试
   流程设置）。
4. 在 UI 中，设置 → OBS 连接 → 测试连接必须报告已连接。
5. 将 `BGS_OBS__MODE=real`（或 `auto`）设为真实录像。

`auto` 绝不回退到模拟。如果 OBS 缺失，录像会被标记为 `UNAVAILABLE`；
做演示时请显式使用 `mock`。

## 数据布局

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

## 数据库迁移

当 `BGS_AUTO_MIGRATE=true` 时，API 在启动时运行 `alembic upgrade head`。
从 `services/local-api` 手动升级：

```powershell
..\..\.venv\Scripts\python -m alembic upgrade head
..\..\.venv\Scripts\python -m alembic current
```

在真实用户数据上执行手动迁移前，请备份 `data\battlegrounds.db`。

## 故障排除

| 现象 | 检查项 |
| --- | --- |
| UI 显示“API unreachable” | API 是否在 8787？查看 `data\logs\app.log`、`dev-api.err.log` |
| 端口 8787/1420 被占用 | 先执行 `.\scripts\dev-stop.ps1` 再重启 |
| Power.log 缺失 | 设置 → 重新发现；校验文件夹；检查炉石传说 `log.config` |
| 采集代理卡在 GAME DETECTED | 可能有对局正在运行但没有日志源；检查 `/agent/status` |
| OBS 未连接 | OBS 是否运行、websocket 是否启用、密码密钥是否正确、端口 4455 |
| 录像 FAILED | `recording.error_message` 和 `dev-api.err.log`；ffprobe 是否可用？ |
| Tauri 构建失败 | 是否安装 Rust？`cargo --version`；WebView2 是否存在 |

## 关闭与恢复

`dev-stop.ps1` 会终止进程树并释放端口。API 的生命周期在 Ctrl+C 时也会停止
采集代理。下次启动时，恢复逻辑会将任何仍处于打开状态的对局/录像标记为
`INTERRUPTED`，并设置 `stop_reason=AGENT_RESTART`；不会残留陈旧的
`RECORDING` 状态。

## 卸载

停止应用，然后删除仓库和数据根目录（生产环境为
`%LOCALAPPDATA%\BattlegroundsStudio`）。不要静默删除用户的数据根目录；
除非用户确认，否则保留录像。
