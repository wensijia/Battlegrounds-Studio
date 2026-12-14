> **中文** · [English](README.en.md)

# Battlegrounds Studio

面向 Windows、本地优先的《炉石传说：酒馆战棋》工作台：它检测游戏、通过 OBS 录制对局、
以被动方式读取 `Power.log`，并把游戏时间线与录像关联起来。所有数据都留在你自己的机器上。

![仪表盘](docs/images/dashboard.png)

## 目前可用的功能

- **采集代理** —— 检测 `Hearthstone.exe`，发现当前带时间戳的日志文件夹，增量跟踪
  `Power.log`，并自动启动/停止 OBS。
- **对局库** —— 每局游戏一条对局记录，包含来源、置信度、结果、英雄、录像状态和事件时间线。
- **录像** —— 可在页面内播放，并关联到产生它的对局；元数据（时长、大小、编码、分辨率、
  帧率）通过 ffprobe 探测。
- **对局分析** —— 在录像时间轴上呈现经核实的购买、出售、刷新、三连、英雄伤害、战斗起止、战斗伤害统计、奖励候选和排名事件；对无法确认的奖励选择与单场战斗胜负明确标记为未知；
  提供可解释的高光片段评分，以及可编辑、接受或拒绝的候选片段。第一名对局会自动分析；
  每个对局都有手动重新分析操作。
- **视频生产** —— 默认使用 `battlegrounds_full_replay` 模板：粉色开场文字、完整对局
  主体、互动引导、片尾与结束渐隐；独立音轨（游戏原声/BGM A/BGM B/配音预留）混音，
  BGM 文件在触发渲染时选择、不写入模板；
  两遍响度归一化到 -14 LUFS，优先 NVENC 并自动回退；高光短片支持竖屏 1080×1920
  与 ASS 字幕。输出分辨率按源素材判定，不放大低分辨率录像；原始录像只读。任务
  持久化、可重试/取消；修改模板后可在视频库重新渲染，旧成片保留；成片通过
  ffprobe 与 EBU R128 检查后才写入 `data/videos`。
  智能变速引擎按事件时间轴把完整对局切成连续分段：关键操作、战斗与终局原速，
  普通招募/思考/等待加速，默认目标 10 分钟；分析页可预览时间轴、逐段改速或锁定。
- **模板管理** —— 内置模板之外，可在应用内新建、编辑和删除自定义剪辑模板：开场、
  互动引导、片尾、HUD、音轨与混音、响度目标和输出参数都保存在当前档案；也可粘贴
  完整模板 JSON 导入草稿。模板只影响之后渲染的成片，原始录像不变。
- **档案** —— 最多 8 个本地档案，各自拥有隔离的对局与录像。
- **恢复** —— 重启后会把未完成的对局/录像标记为 `INTERRUPTED`，而不是让它们卡住。
- **桌面界面** —— Vue 3 + TypeScript + Pinia 深色界面，支持 WebSocket 实时更新，并附带
  Tauri 2 外壳脚手架。默认以中文发布，顶栏提供中文/英文切换。
- **诊断** —— 应用内日志页面展示结构化的应用检查点，支持按级别/关键词过滤和自动刷新，
  因此无需打开文件即可追踪采集问题。
- **清理** —— 有问题的对局记录可以从对局列表或详情页删除。确认弹窗提供“同时删除
  本地录像”选项；默认只隐藏数据库记录，原始录像保留在磁盘上。
- **Mock 模式** —— 显式设置 `BGS_OBS__MODE=mock` 可在没有 OBS 的情况下为开发生成真实、
  可播放的测试视频。

阶段 4 已实现模板化的完整对局渲染、高光短片与封面。尚未实现：智能静止检测的
建议列表、LLM 解说、TTS 和发布。
**不支持任何平台上传（包括 Bilibili）。**

## 界面截图

| 对局详情 | 设置 |
| --- | --- |
| ![对局详情](docs/images/session-detail.png) | ![设置](docs/images/settings.png) |

| 对局分析 | 诊断 |
| --- | --- |
| ![对局分析](docs/images/session-analysis.png) | ![诊断](docs/images/logs.png) |

| 视频库 | 录像库 |
| --- | --- |
| ![视频库](docs/images/videos.png) | ![录像库](docs/images/recordings.png) |

| 删除确认 | 证据时间线 |
| --- | --- |
| ![删除确认](docs/images/delete-dialog.png) | ![证据时间线](docs/images/session-analysis-evidence.png) |

## 快速开始（Windows 11）

```powershell
# 在仓库根目录执行
.\scripts\check-env.ps1
.\scripts\setup.ps1
.\scripts\dev-start.ps1          # 未安装 OBS 时加 -MockObs
```

- 界面：<http://127.0.0.1:1420>
- API：<http://127.0.0.1:8787>（文档：`/docs`）
- 停止：`.\scripts\dev-stop.ps1`

界面以中文启动。使用顶栏的语言选择器切换到英文；该选择会记录在此浏览器中。

环境要求：Python 3.12+、Node.js 20 和 pnpm 9，`PATH` 中需有 FFmpeg/ffprobe。
真实录制需要 OBS Studio 28+ 与 obs-websocket 5.x。仅在构建原生 Tauri 外壳时才需要 Rust。

## 采集工作原理

```text
Hearthstone.exe ──psutil──► agent
Power.log ──► tailer (byte offset) ──► parser ──► session + events
                                             └──► OBS recorder ──► recording
                                                    └──► ffprobe metadata
```

1. 采集代理会注意到游戏进程并重新扫描，因为每次启动都会创建新的
   `Logs\Hearthstone_<timestamp>\Power.log`。
2. `CREATE_GAME` 会开启对局；首个实时随从购买事件才启动录制，因此英雄选择阶段不会进入成片。
3. `GAME_ENDED`（或进程退出）会停止 OBS、探测文件并把它关联到对局。
4. 持久化的字节偏移量意味着重启后可以继续跟踪，而不会重放旧对局。

日志仅作为文件读取。应用从不注入代码、挂钩游戏进程或读取游戏内存。
参见 [docs/05-game-log-analysis.md](docs/05-game-log-analysis.md)。

## 仓库结构

```text
apps/desktop/          Vue 3 + TypeScript 界面与 Tauri 2 外壳
services/local-api/    FastAPI、SQLAlchemy 模型、采集代理与测试
docs/                  产品、架构、API、安全、测试文档与 ADR
scripts/               安装、环境检查、dev-start、dev-stop、UI 冒烟测试
data/                  运行时数据（已 git 忽略）
```

## 开发命令

```powershell
# 后端
.\.venv\Scripts\python -m pytest services\local-api\tests -q
.\.venv\Scripts\python -m ruff check services\local-api\app services\local-api\tests
.\.venv\Scripts\python -m mypy services\local-api\app

# 前端
pnpm --dir apps\desktop typecheck
pnpm --dir apps\desktop lint
pnpm --dir apps\desktop test
pnpm --dir apps\desktop build

# 无头 UI 冒烟测试（需 API 已启动，使用 Edge）
.\.venv\Scripts\python scripts\ui-smoke.py
```

## 文档

- [01 产品需求](docs/01-product-requirements.md)
- [02 架构](docs/02-architecture.md)
- [03 数据库设计](docs/03-database-design.md)
- [04 API 规范](docs/04-api-specification.md)
- [05 游戏日志分析](docs/05-game-log-analysis.md)
- [06 视频流水线](docs/06-video-pipeline.md)
- [07 发布适配器](docs/07-publish-adapters.md)
- [08 安全](docs/08-security.md)
- [09 测试计划](docs/09-test-plan.md)
- [10 部署](docs/10-deployment.md)
- [架构决策记录](docs/decisions/)

## 状态

阶段 0（基础）、阶段 1（档案/工作台）、阶段 2（游戏检测、日志读取、OBS 录制、对局关联、
恢复）、阶段 3（经核实的对局事件、录像时间线、可解释的高光评分与候选片段）和阶段 4
（模板化完整对局、高光短片、独立音轨混音、封面与质量检查）均已实现。阶段 3 的分析会在
第一名对局后自动执行，也可从对局分析页手动触发。已用真实 OBS、20 局真实对局与
`Power.log` 验证。
已知缺口：

- 缺少 Rust/cargo，因此这里未编译 Tauri 包。
- LLM 解说、TTS 与发布仍属于后续阶段；不支持任何平台上传。

## 版本控制

规范仓库为 `git@github.com:wensijia/Battlegrounds-Studio.git`。`data/` 下的运行时数据、
Python 的 `.venv/` 以及前端 `node_modules/` 均被忽略；源代码、文档、脚本和测试纳入版本控制。

## 安全

- 不访问游戏内存，不注入，也不自动化游戏操作。
- 不使用明文凭据；OBS 密钥使用 Windows DPAPI。
- 本地 API 仅绑定到 `127.0.0.1`。
- 发布需要显式的人工审批记录（尚未实现）。

这是一个个人使用的本地工具。Hearthstone 和 Blizzard Entertainment 是其各自所有者的商标；
本项目与它们无关联。
