> **中文** · [English](02-architecture.en.md)

# 02 — 架构

## 结构

```text
┌──────────────────────────────┐        ┌──────────────────────────────────┐
│ apps/desktop (Vue 3 + TS)    │  HTTP  │ services/local-api (FastAPI)     │
│ Pinia store, hash router     │◄──────►│ /api/v1 REST + /api/v1/ws        │
│ Vite dev server (1420)        │   WS   │ serves built SPA in production   │
└──────────────────────────────┘        │                                  │
                                        │  CaptureAgent (asyncio task)     │
                                        │   ├─ psutil process detection    │
                                        │   ├─ log discovery               │
                                        │   ├─ PowerLogTailer              │
                                        │   ├─ PowerLogParser              │
                                        │   └─ Recorder → OBS adapter      │
                                        │                                  │
                                        │  SQLite (WAL) via SQLAlchemy 2   │
                                        └──────────────────────────────────┘
```

一个进程同时提供 API 和（可选的）构建后的 UI。Tauri 外壳把同一个 SPA 包装成原生窗口。
没有服务端调度器：采集代理是 API 进程内受监督的 asyncio 任务，每次状态变更都会先写入
SQLite，然后才发布 WebSocket 通知。

## 后端包

| 路径 | 职责 |
| --- | --- |
| `app/core/config.py` | `Settings`（pydantic-settings，`BGS_` 前缀）、存储路径、OBS 与代理设置 |
| `app/core/db.py` | 引擎工厂（WAL/外键/忙等待超时）、数据库会话工厂 |
| `app/core/logging.py` | structlog + 轮转文件日志、敏感信息脱敏 |
| `app/core/paths.py` | `StorageLayout`、路径包含校验 |
| `app/core/security.py` | `SecretStore` 协议、DPAPI 实现、内存存储 |
| `app/core/events.py` | 进程内扇出到 WebSocket 客户端 |
| `app/models/` | 第 9 节所有表的 SQLAlchemy 2 模型 |
| `app/schemas/` | Pydantic 请求/响应模型 |
| `app/services/` | 档案、配置、对局、仪表盘、目录统计、分析运行 |
| `app/agent/` | 采集循环，以及进程、日志和 OBS 适配器 |
| `app/analysis/` | 时间线映射、事件检测器、评分规则、片段生成 |
| `app/video/` | 时间线 JSON、模板、ASS 字幕、封面、FFmpeg 渲染、QC、渲染任务队列 |
| `app/api/` | 路由、依赖、WebSocket 端点 |
| `app/container.py` | 组合根：设置 → 引擎 → 服务 → 代理 |
| `app/main.py` | 应用工厂、生命周期、错误信封、SPA 托管 |
| `migrations/` | Alembic 环境与初始 schema |

## 采集流程

1. `CaptureAgent._tick()` 每隔 `capture_poll_seconds` 轮询一次进程列表（`psutil`）。
2. 当炉石传说首次出现时，`rescan()` 会让缓存的日志文件夹失效，因为每次启动游戏都会写入
   一个带时间戳的新文件夹。
3. `discover_log_dirs()` 对候选路径排序（手动覆盖、`BGS_AGENT__LOG_DIR`、运行进程路径、
   已知安装位置、磁盘扫描）。最终选择包含 `Power.log` 的最新文件夹。
4. `PowerLogTailer` 只读取已持久化偏移量之后的字节。新文件的首次读取从 EOF 开始，因此
   不会重放旧对局。
5. `PowerLogParser.feed()` 产出带置信度评分的 `ParsedEvent`。
6. `GAME_STARTED` 创建 `game_session`（来源 `LOG`）并启动录像器。`GAME_ENDED` 在
   `GAME_ENDED` 后监听 `LoadingScreen.log` 的 `GAMEPLAY → BACON` 场景卸载标记，
   在玩家离开对局棋盘后 1 秒停止；若日志不可用，则以
   `capture_post_game_max_wait_seconds`（默认 60 秒）为兜底上限。
7. 停止时，ffprobe 元数据写入 `recording` 行；对局被标记为 `COMPLETED`，事件总线发布
   `session.ended`。
8. 每个事件都会插入 `game_event`，尾部读取器的偏移量持久化到 `log_source_state`，
   以便重启后从正确的字节位置继续。

## 失败处理

- OBS 不可用：录像行变为 `UNAVAILABLE`/`FAILED`，并带上 `error_message`；对局仍会
  正常结束。
- 日志文件消失或轮转：尾部读取器报告 `rotated`；代理在下一次轮询时重新解析日志源。
- 进程退出但没有 `GAME_ENDED`：对局在 30 秒宽限期后停止，并记录为 `PROCESS_EXIT`。
- API 重启：恢复流程把未结束的对局/录像标记为 `INTERRUPTED`，并设置
  `stop_reason=AGENT_RESTART`；不会残留虚假的“录制中”状态。
- 数据库写入按事件事务化；插入失败会记录日志，但不会中断采集循环。

## 前端结构

| 路径 | 职责 |
| --- | --- |
| `src/api/client.ts` | Fetch 封装、错误信封、感知 Tauri 的源地址、WS URL |
| `src/api/index.ts` | 类型化端点模块（`profileApi`、`agentApi` 等） |
| `src/stores/app.ts` | 仪表盘状态、WebSocket 重连、toast 提示、操作 |
| `src/views/` | 仪表盘、对局、对局详情、录像、档案、设置 |
| `src/components/` | 状态标签、统计卡片、空状态、页面头部 |
| `src/router.ts` | Hash 历史模式，使深链接在 Tauri 和静态托管中可用 |

UI 以只读为主：它渲染服务器状态，并调用显式的操作端点。它从不自行推断游戏事实。

## 边界与适配器

OBS、游戏日志、FFmpeg、LLM、TTS 和发布都是适配器接缝。阶段 0–2 只实现了 OBS 与日志
适配器（外加 ffprobe 元数据读取和模拟录像器）。视频渲染与发布是刻意缺省的；参见
`06-video-pipeline.md` 和 `07-publish-adapters.md`。
