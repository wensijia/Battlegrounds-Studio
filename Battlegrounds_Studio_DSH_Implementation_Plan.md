# Battlegrounds Studio：酒馆战棋 AI 自动视频生产平台

## 产品需求、技术设计与 DSH 实施计划

-   文档版本：1.0
-   日期：2026-12-10
-   产品代号：Battlegrounds Studio
-   目标平台：Windows 11
-   产品形态：本地优先桌面软件，预留多设备/多玩家扩展能力
-   自动化目标：自动录制、自动分析、自动剪辑、自动生成包装素材；人工确认后发布
-   首发内容：完整对局视频 + 精彩短视频
-   首发发布平台：Bilibili（发布适配器设计为可扩展）

------------------------------------------------------------------------

# 1. 项目概述

## 1.1 产品目标

构建一套针对《炉石传说：酒馆战棋》的自动视频生产软件。玩家正常游戏即可，系统自动完成：

1.  检测游戏启动、对局开始和结束。
2.  自动控制 OBS 录制游戏画面与声音。
3.  采集可用的游戏日志事件，并与录像时间轴关联。
4.  对每局游戏进行结构化分析和精彩程度评分。
5.  自动生成完整对局视频和多个精彩短视频。
6.  自动生成标题、简介、字幕、配音、背景音乐和封面。
7.  将成品送入人工审核队列。
8.  人工批准后自动上传到 Bilibili 等平台。
9.  跟踪上传、审核、发布状态并归档。

## 1.2 产品原则

-   本地优先：原始录像和个人数据默认留在本机。
-   被动采集：只读游戏日志和屏幕画面，不修改游戏进程、不注入、不自动操作游戏。
-   可降级：日志不可用时仍能录制；AI 服务不可用时仍能完成规则剪辑。
-   可恢复：任务状态持久化，应用重启后可恢复未完成任务。
-   多用户隔离：玩家资料、配置、素材、平台账号、任务和文件相互隔离。
-   人工把关：默认禁止未经人工批准自动发布。
-   可插拔：AI、TTS、平台上传、录制和剪辑能力均通过适配器隔离。
-   可审计：记录任务输入、输出、耗时、模型、错误和人工审核操作。

## 1.3 非目标（第一版不做）

-   不做实时游戏辅助、自动操作或对局决策。
-   不读取或修改游戏进程内存。
-   不修改游戏客户端文件（除用户明确授权的日志配置外，首版建议也不自动修改）。
-   不做云端 SaaS、多租户计费和公开用户注册。
-   不做自动直播。
-   不做 AI 生成或重绘游戏主体画面。
-   不保证平台一定提供可供个人开发者使用的自动上传 API；先验证官方能力。
-   不在首版实现复杂的多机分布式任务调度。

------------------------------------------------------------------------

# 2. 用户场景与核心流程

## 2.1 主要用户场景

### 场景 A：玩家正常游戏

玩家启动客户端，Agent 检测到炉石进程后检查 OBS
状态并进入待录制状态。检测到对局开始后创建 session
并开始录制；对局结束后停止录制或按配置延迟停止。

### 场景 B：自动分析与视频生产

录像完成后，分析服务读取事件记录和视频元数据，生成对局摘要、精彩事件时间点和评分。达到阈值的对局创建视频生产任务。

### 场景 C：审核发布

完整视频和短视频生成后进入审核中心。用户可以预览、修改标题简介、替换封面、调整片段起止点、重新生成。批准后进入上传队列。

### 场景 D：多玩家管理

管理员可创建多个玩家资料。每个玩家配置独立日志来源、OBS
场景、录制参数、视频模板、AI
配置、音乐库范围和发布账号。第一版同一主机上的单个游戏实例在任一时刻只归属一个活动玩家会话。

## 2.2 端到端流程

``` mermaid
flowchart TD
 A[Windows 启动] --> B[本地 Agent 启动]
 B --> C[检测 Hearthstone 进程]
 C --> D[检测/连接 OBS]
 D --> E[等待对局事件]
 E --> F[创建 Game Session]
 F --> G[开始录制]
 G --> H[日志事件持续采集]
 H --> I[对局结束]
 I --> J[停止录制并校验文件]
 J --> K[解析事件和录像时间轴]
 K --> L[精彩程度评分]
 L --> M{是否达到制作阈值}
 M -->|否| N[归档录像和分析数据]
 M -->|是| O[创建视频任务]
 O --> P[完整视频生产]
 O --> Q[短视频生产]
 P --> R[生成包装素材]
 Q --> R
 R --> S[审核队列]
 S --> T{人工批准}
 T -->|退回| U[修改/重新生成]
 U --> S
 T -->|批准| V[上传任务]
 V --> W[上传状态跟踪]
 W --> X[发布记录归档]
```

------------------------------------------------------------------------

# 3. 技术架构与技术选型

## 3.1 推荐技术栈

  ---------------------------------------------------------------------------------------
  层次                    技术                         用途
  ----------------------- ---------------------------- ----------------------------------
  桌面客户端              Tauri 2 + Vue 3 + TypeScript Windows 桌面 UI

  本地服务                Python 3.12+、FastAPI        REST API、WebSocket、业务服务

  数据库                  SQLite                       第一版本地持久化

  ORM/迁移                SQLAlchemy 2、Alembic        数据模型和迁移

  任务调度                SQLite 持久化任务表 +        任务状态、重试、并发控制
                          asyncio worker               

  游戏进程检测            psutil / Windows API         进程状态

  游戏事件采集            Power.log 被动读取           对局事件

  画面识别                OpenCV；必要时 OCR           阶段/结果辅助识别

  录制                    OBS Studio 28+               游戏画面和声音录制

  OBS 控制                obs-websocket 5.x            开始、停止、状态查询

  视频处理                FFmpeg / ffprobe             剪辑、拼接、转码、字幕、音频混合

  图片处理                Pillow / SVG 模板            封面生成

  AI 接入                 OpenAI-compatible Provider   摘要、标题、描述、解说
                          Adapter                      

  TTS                     TTS Provider Adapter         配音

  前端状态                Pinia + TanStack             状态管理和 API 缓存
                          Query（可选）                

  日志                    structlog / Python logging   结构化日志

  测试                    pytest、Vitest、Playwright   后端、前端、端到端测试
  ---------------------------------------------------------------------------------------

版本必须在仓库中锁定；不要在不同模块中使用未锁定的 `latest` 依赖。

## 3.2 架构图

``` mermaid
flowchart TB
 subgraph Desktop[Windows Desktop]
  UI[Tauri + Vue 3]
  Agent[Local Capture Agent]
  OBS[OBS Studio]
  HS[Hearthstone]
  Logs[Power.log / other logs]
  UI <--> API[FastAPI Local API]
  Agent --> API
  Agent <--> OBS
  HS --> Logs
  Agent --> Logs
 end
 subgraph Core[Local Backend]
  API --> Domain[Domain Services]
  Domain --> DB[(SQLite)]
  Domain --> Queue[Persistent Job Queue]
  Queue --> Recorder[Recording Worker]
  Queue --> Analyzer[Game Analysis Worker]
  Queue --> Editor[Video Render Worker]
  Queue --> Publisher[Publish Worker]
  Analyzer --> DB
  Editor --> DB
  Publisher --> DB
 end
 subgraph External[External Providers]
  LLM[LLM Provider]
  TTS[TTS Provider]
  Bili[Bilibili Platform]
 end
 Analyzer <--> LLM
 Editor <--> TTS
 Publisher <--> Bili
```

## 3.3 进程边界

建议拆成以下进程，避免 UI 卡顿或视频处理阻塞 API：

1.  `desktop-ui`：Tauri + Vue。
2.  `local-api`：FastAPI。
3.  `capture-agent`：游戏检测、日志监控、OBS 控制。
4.  `job-worker`：分析、剪辑、封面、TTS、上传任务。
5.  `obs`：独立 OBS 进程。

首版可由一个 Python Worker
进程承载多种队列，但内部必须按任务类型隔离并发池。FFmpeg
子进程必须设置超时、退出码检查和资源限制。

------------------------------------------------------------------------

# 4. 游戏采集与录制设计

## 4.1 采集原则

采用"日志优先、画面辅助"的策略：

-   读取 Hearthstone 日志目录中的 Power.log 等日志文件。
-   只读打开文件，支持文件轮转、重建、截断和编码异常。
-   不读取游戏进程内存，不注入 DLL，不 Hook 游戏进程。
-   画面识别用于补充日志中缺失或不可靠的状态。
-   日志解析失败不能阻断录像。

Hearthstone
日志格式和字段可能随版本变化。解析器必须版本化，并保存原始事件行以便回放和排错。

## 4.2 日志采集

实现 `GameLogWatcher`：

-   自动发现常见日志目录；允许用户手动指定路径。
-   检测 `Power.log` 文件创建、更新、轮转。
-   以增量方式读取，保存文件 inode/路径、偏移量和最后读取时间。
-   支持重新启动后从上次 offset 恢复。
-   原始日志行可按配置保留，默认仅保留必要的排错窗口。
-   解析器输出统一事件，不允许业务层直接依赖原始日志字符串。

统一事件示例：

``` json
{
  "event_id": "evt_xxx",
  "session_id": "session_xxx",
  "event_type": "GAME_PHASE_CHANGED",
  "event_time": "2026-12-10T10:20:30.123+08:00",
  "game_elapsed_ms": 125000,
  "source": "POWER_LOG",
  "confidence": 0.96,
  "payload": {
    "phase": "COMBAT"
  },
  "parser_version": "0.1.0"
}
```

事件类型至少预留：

-   GAME_DETECTED
-   GAME_STARTED
-   GAME_PHASE_CHANGED
-   TURN_CHANGED
-   HERO_IDENTIFIED
-   PLAYER_RESULT
-   COMBAT_STARTED
-   COMBAT_ENDED
-   TRIPLE_CREATED（仅当日志确实能识别时）
-   GAME_ENDED
-   UNKNOWN_EVENT

不要在未验证前承诺日志能提供所有阵容、战斗细节或最终排名。每种事件需通过真实样本确认准确率。

## 4.3 OBS 控制

实现 `ObsController` 适配器：

-   连接本机 OBS WebSocket。
-   检查 OBS 版本、连接状态和场景。
-   录制开始前检查磁盘剩余空间。
-   开始录制后校验 OBS 状态。
-   对局结束后按策略延迟停止。
-   断线自动重连，但不得重复创建同一 session 的录像任务。
-   保存 OBS 输出文件路径、文件大小、时长、编码信息。
-   对录制异常生成告警并在 UI 展示。

OBS WebSocket
必须启用密码认证，只绑定本机回环地址，除非用户明确配置可信局域网访问。密码存储在
Windows Credential Manager 或加密配置中，不得明文写入数据库或日志。

## 4.4 录像策略

首版建议： - 录制画面：游戏窗口或指定显示器。 -
默认输出：MKV，避免意外中断导致整个文件损坏。 - 完成后可由 OBS remux 或
FFmpeg 转为 MP4。 - 视频编码优先使用显卡硬件编码（NVIDIA NVENC / Intel
QSV / AMD AMF），不可用时回退软件编码。 - 默认 1080p、60
FPS；用户可调节。 - 游戏结束后延迟停止 5--15 秒，具体可配置。 -
文件命名包含玩家 ID、日期、session ID。 -
原始视频只读归档，剪辑产物写入独立目录。

## 4.5 录制验收

-   启动游戏后能检测到进程。
-   对局开始后 5 秒内进入录制状态（以本机性能和日志事件可用性为前提）。
-   对局结束后能停止并校验录像。
-   OBS 重启或断连后可恢复并记录故障。
-   游戏日志不可用时仍可手动或按进程生命周期录制。
-   同一场对局不会产生重复录制任务。
-   至少连续测试 20 局，录像文件均可播放，记录漏录和误录情况。

------------------------------------------------------------------------

# 5. 对局分析与精彩片段识别

## 5.1 分析流水线

1.  读取 session 事件。
2.  将事件时间映射到视频时间轴。
3.  读取视频关键帧和音频峰值（可选）。
4.  根据规则生成候选精彩片段。
5.  计算精彩程度分数。
6.  生成结构化摘要。
7.  产出可编辑的 Highlight 列表。

## 5.2 时间轴校准

日志时间与 OBS
录制时间并非天然一致。必须在录制开始、停止时记录单调时钟和墙上时钟，并在可用时记录游戏事件时间。使用校准点建立映射：

`video_time = a * event_time + b`

第一版可先采用偏移量 `b`，若长时间录制出现漂移再引入线性校准
`a`。对无法确定时间的事件使用低置信度标记，不允许自动生成精确剪辑点。

## 5.3 精彩片段评分

首版采用可解释规则评分，不依赖 LLM 实时决定是否剪辑。

建议特征：

  特征                                     初始分值
  ------------------------------------- -----------
  游戏最终排名靠前                           10--20
  决赛阶段                                        5
  战斗胜利且优势明显                              3
  战斗结果反转/低血量获胜（若可识别）             8
  三连或关键发现（若可识别）                   5--8
  关键阵容成型（人工规则或模型判断）          5--10
  画面/音频显著变化                            1--4
  事件完整性和时间戳置信度                乘数 0--1

以上分值是待校准的初始参数，不是已经验证的游戏价值判断。

总分建议归一化为 0--100，并保存每项特征的贡献值。

初始策略： - 80--100：自动生成完整视频和短视频。 -
60--79：生成短视频候选，完整视频按用户设置决定。 -
40--59：只归档，允许手动挑选。 - 0--39：默认不生产视频。

阈值必须可在 UI 中配置。

## 5.4 候选片段边界

每个精彩事件建议提取： - 事件前缓冲：5--15 秒。 - 事件后缓冲：8--20
秒。 - 最短片段：15 秒。 - 最长片段：90 秒。 - 相邻片段重叠或间隔小于 5
秒时，允许合并。 - 片段边界可人工调整。

不要把一条事件简单截成一个片段；应结合事件前因后果，避免只保留结果而没有铺垫。

## 5.5 AI 的职责

LLM 仅负责： - 将结构化事件转成自然语言摘要。 -
生成标题、简介、标签建议。 - 根据已确认事件生成解说稿。 -
对候选片段做辅助排序。

LLM 不负责： - 作为唯一事实来源判断排名、英雄或卡牌。 -
在无证据情况下编造游戏事件。 - 自动决定发布。 -
直接操作本地文件或平台账号。

AI 输入采用结构化 JSON，输出使用 Pydantic schema
校验；校验失败重试一次，仍失败则退回规则模板。

------------------------------------------------------------------------

# 6. 视频生产设计

## 6.1 视频类型

### A. 完整对局视频

-   保留整局游戏核心过程。
-   可按配置删除长时间无变化的等待区段，但默认保留完整性。
-   可添加片头、章节字幕、结尾排名卡片。
-   默认保留游戏原声。
-   可选添加低音量背景音乐。
-   16:9，优先 1080p。

### B. 精彩短视频

-   从 Highlight 候选片段生成。
-   一局可产出 1--5 个候选，数量可配置。
-   默认 16:9 横屏；另提供 9:16 竖屏模板。
-   画面主体优先保持完整，不应简单裁掉游戏关键区域。
-   竖屏可采用"上方标题/下方游戏画面"或模糊背景填充方式。
-   建议时长 30--90 秒，可配置。

## 6.2 渲染流水线

``` mermaid
flowchart LR
 A[原始录像] --> B[ffprobe 元数据]
 B --> C[剪辑时间轴 JSON]
 C --> D[FFmpeg 裁剪/拼接]
 D --> E[字幕 ASS]
 E --> F[音频混合]
 F --> G[封面生成]
 G --> H[最终 MP4]
 H --> I[质量校验]
 I --> J[审核队列]
```

所有剪辑必须由可复现的 `timeline.json`
驱动。时间轴至少记录源文件、起止时间、画面比例、音轨、字幕、转场和片头片尾。

## 6.3 配乐与音频

-   默认优先保留游戏原声。
-   背景音乐来自用户导入且有明确授权的素材。
-   每个音乐素材保存来源、许可类型、授权凭证/链接和适用范围。
-   游戏声音与背景音乐分别控制音量。
-   语音、游戏音效、背景音乐混音时避免削波。
-   不得默认使用来源不明的热门歌曲。

## 6.4 字幕与配音

字幕类型： - 事件字幕：如"关键三连""决赛开始"。 - 解说字幕：AI
生成的口播文本。 - 标题字幕：视频开头和章节。 -
结尾字幕：排名和对局摘要。

配音： - 先生成脚本，再 TTS。 - 每段配音与时间轴片段绑定。 - 支持关闭 AI
配音。 - 支持多种音色配置，但音色授权必须符合供应商条款。

## 6.5 封面

第一版用模板化生成： - 游戏截图作为主体。 - 文字标题由 AI
提供候选，用户审核。 - 玩家可配置字体、颜色、角标和模板。 -
不直接复制其他 UP 主封面。 - 不生成误导性排名或不存在的卡牌画面。

## 6.6 视频质量校验

渲染完成后执行： - 文件存在且大小大于阈值。 - ffprobe 能正常解析。 -
视频时长与时间轴预期接近。 - 音视频流存在。 - 分辨率和帧率符合配置。 -
首尾帧非全黑（允许用户关闭）。 - 音频峰值不过载。 -
生成缩略图供审核页展示。

------------------------------------------------------------------------

# 7. 人工审核与平台发布

## 7.1 审核中心

每个视频条目显示： - 玩家、对局日期、最终排名（有可靠数据时）。 -
视频类型、时长、分辨率、文件大小。 - 标题、简介、标签、封面。 -
视频预览。 - 对应精彩片段时间轴。 - AI 生成说明和低置信度提示。 -
批准、退回、编辑、删除按钮。

审核动作必须记录： - 操作者 - 操作时间 - 操作类型 - 修改前后内容 -
退回原因

## 7.2 发布流程

1.  用户选择已审核的视频。
2.  选择发布平台和平台账号。
3.  校验标题、简介、封面、分区、标签等字段。
4.  上传前再次确认。
5.  执行上传。
6.  记录平台返回的稿件 ID。
7.  查询上传/审核/发布状态。
8.  状态变化后更新 UI。

## 7.3 Bilibili 接入策略

按以下优先级实施：

1.  研究 Bilibili
    官方开放平台的身份认证、应用资质、稿件分发能力和审核要求。
2.  申请并验证正式接口权限。
3.  若官方接口不满足个人账号或目标场景，首版采用"导出成品 +
    打开创作中心 + 人工完成上传"的安全降级方案。
4.  浏览器自动化只能作为经用户明确启用的可选适配器，不作为核心依赖；不得绕过验证码、风控或平台限制。
5.  不使用来源不明的第三方上传脚本，不在日志中保存 Cookie 或密码。

首版验收重点是：人工审核后能可靠进入发布流程；若官方自动上传权限尚未取得，应明确标注"待人工上传"，不可伪装成自动发布成功。

## 7.4 平台适配器接口

``` python
class PublishProvider:
    async def authorize(self) -> bool: ...
    async def validate_metadata(self, metadata) -> list: ...
    async def upload(self, video_path, metadata) -> UploadResult: ...
    async def query_status(self, remote_id) -> PublishStatus: ...
```

平台状态至少区分：
`DRAFT_READY`、`WAITING_UPLOAD`、`UPLOADING`、`UPLOADED`、`UNDER_REVIEW`、`PUBLISHED`、`REJECTED`、`FAILED`。

------------------------------------------------------------------------

# 8. 多玩家与权限隔离

## 8.1 第一版多玩家范围

第一版实现同一台 Windows 主机上的多个玩家 Profile：

-   玩家资料管理。
-   每个玩家独立录制配置。
-   每个玩家独立视频模板。
-   每个玩家独立音乐/素材范围。
-   每个玩家独立 AI 配置引用。
-   每个玩家独立平台账号授权。
-   每个玩家独立审核队列。
-   数据库所有业务表带 `owner_id` 或 `profile_id`。

第一版不做多台电脑的中心化调度，但 API 和 Agent 注册协议应预留
`device_id`。

## 8.2 未来多设备扩展

未来演进为：

-   Central Server：用户、任务、发布、元数据管理。
-   Desktop Agent：每台电脑负责本机游戏检测和录制。
-   Object Storage：原始录像和成品文件存储。
-   PostgreSQL：中心化数据库。
-   Redis / RabbitMQ：分布式任务队列（达到规模后再引入）。

不要在第一版引入 Kubernetes、微服务集群或复杂消息中间件。

## 8.3 安全要求

-   API 默认只监听 `127.0.0.1`。
-   多设备模式启用后才允许局域网/公网访问，并增加认证、TLS 和设备令牌。
-   平台令牌加密保存，优先使用 Windows Credential Manager。
-   用户文件路径必须经过目录白名单校验，防止路径穿越。
-   所有用户数据访问都必须校验 profile 权限。
-   上传任务不可跨用户读取视频。
-   日志不得记录密码、Cookie、完整访问令牌。
-   提供删除玩家资料和清理其数据的功能，并在删除前提示影响范围。

------------------------------------------------------------------------

# 9. 数据库设计

第一版使用 SQLite，所有表包含
`created_at`、`updated_at`。需要软删除的表增加 `deleted_at`。

## 9.1 核心表

### user_profile

-   id
-   display_name
-   avatar_path
-   is_active
-   settings_json
-   created_at
-   updated_at

### device

-   id
-   profile_id
-   device_name
-   hostname
-   agent_version
-   last_seen_at
-   status

### game_session

-   id
-   profile_id
-   device_id
-   game_mode
-   started_at
-   ended_at
-   result_rank
-   hero_id
-   game_build
-   recording_status
-   analysis_status
-   highlight_score
-   summary_json
-   created_at

### game_event

-   id
-   session_id
-   event_type
-   event_time
-   video_time_ms
-   source
-   confidence
-   payload_json
-   parser_version

### recording

-   id
-   session_id
-   source_path
-   output_path
-   duration_ms
-   file_size
-   codec
-   resolution
-   fps
-   status
-   checksum

### highlight

-   id
-   session_id
-   start_ms
-   end_ms
-   score
-   category
-   title
-   explanation
-   confidence
-   selected
-   metadata_json

### video_task

-   id
-   profile_id
-   session_id
-   task_type
-   status
-   progress
-   retry_count
-   error_code
-   error_message
-   started_at
-   completed_at

### video_asset

-   id
-   profile_id
-   session_id
-   video_task_id
-   video_type
-   file_path
-   duration_ms
-   resolution
-   file_size
-   title
-   description
-   tags_json
-   cover_path
-   review_status
-   quality_status

### publish_account

-   id
-   profile_id
-   platform
-   account_name
-   credential_ref
-   status
-   metadata_json

### publish_task

-   id
-   profile_id
-   video_asset_id
-   publish_account_id
-   status
-   remote_id
-   remote_url
-   retry_count
-   last_error
-   submitted_at
-   published_at

### review_record

-   id
-   video_asset_id
-   reviewer
-   action
-   comment
-   before_json
-   after_json
-   created_at

### system_config

-   id
-   profile_id（可为空，表示全局配置）
-   config_key
-   encrypted_value
-   updated_at

## 9.2 数据库约束

-   所有业务查询必须携带 profile_id 过滤条件。
-   game_event 对 session_id 建索引。
-   highlight 对 session_id 和 score 建索引。
-   video_asset 对 review_status 建索引。
-   publish_task 对 status 和 created_at 建索引。
-   文件删除和数据库删除采用两阶段策略，避免任务运行时误删文件。
-   SQLite 启用 WAL，定期备份数据库。

------------------------------------------------------------------------

# 10. API 设计

API 前缀：`/api/v1`

## 10.1 Profile

  方法     路径             说明
  -------- ---------------- ---------------
  GET      /profiles        玩家列表
  POST     /profiles        创建玩家
  GET      /profiles/{id}   玩家详情
  PUT      /profiles/{id}   修改玩家
  DELETE   /profiles/{id}   删除/停用玩家

## 10.2 Game Sessions

  方法   路径                        说明
  ------ --------------------------- ----------
  GET    /sessions                   对局列表
  GET    /sessions/{id}              对局详情
  GET    /sessions/{id}/events       对局事件
  GET    /sessions/{id}/highlights   精彩片段
  POST   /sessions/{id}/reanalyze    重新分析

## 10.3 Recording

  方法   路径                说明
  ------ ------------------- ----------
  GET    /recording/status   录制状态
  POST   /recording/start    手动开始
  POST   /recording/stop     手动停止
  GET    /recordings         录像列表
  GET    /recordings/{id}    录像详情

## 10.4 Video

  方法   路径                      说明
  ------ ------------------------- ----------------
  GET    /videos                   视频列表
  GET    /videos/{id}              视频详情
  POST   /videos/generate          手动生成
  POST   /videos/{id}/regenerate   重新生成
  PUT    /videos/{id}/metadata     修改标题等信息
  GET    /videos/{id}/preview      预览地址

## 10.5 Review

  方法   路径                   说明
  ------ ---------------------- ----------------
  GET    /reviews/pending       待审核列表
  POST   /videos/{id}/approve   批准
  POST   /videos/{id}/reject    退回
  POST   /videos/{id}/revise    修改后重新生成

## 10.6 Publish

  方法   路径                        说明
  ------ --------------------------- --------------
  GET    /publish/accounts           发布账号
  POST   /publish/accounts           添加账号
  POST   /publish/tasks              创建发布任务
  GET    /publish/tasks              发布任务列表
  GET    /publish/tasks/{id}         发布任务详情
  POST   /publish/tasks/{id}/retry   重试

## 10.7 WebSocket 事件

`/ws/events`

事件： - `agent.status_changed` - `game.detected` -
`recording.started` - `recording.stopped` - `session.completed` -
`analysis.completed` - `video.progress` - `video.generated` -
`review.pending` - `publish.progress` - `publish.completed` -
`task.failed`

WebSocket 只推送状态变化，业务事实仍以数据库为准。

------------------------------------------------------------------------

# 11. 前端页面设计

使用 Vue 3 + TypeScript + Pinia。

## 11.1 页面结构

``` text
工作台
├── 当前玩家
├── 游戏进程状态
├── OBS 连接状态
├── 当前录制状态
├── 今日对局数
├── 待审核视频数
└── 最近任务

玩家管理
├── 玩家列表
├── 新增/编辑玩家
├── 录制配置
├── 视频风格
├── AI 配置
└── 平台账号

对局管理
├── 对局列表
├── 对局详情
├── 事件时间轴
├── 精彩片段
└── 原始录像

视频工厂
├── 生产队列
├── 完整对局
├── 精彩短视频
├── 渲染进度
└── 失败任务

审核中心
├── 待审核
├── 视频预览
├── 标题/简介编辑
├── 封面预览
├── 片段时间轴
├── 批准
└── 退回

发布中心
├── 平台账号
├── 待上传
├── 上传中
├── 审核中
├── 已发布
└── 失败记录

素材中心
├── 音乐
├── 字体
├── 字幕模板
├── 封面模板
└── 授权信息

系统设置
├── OBS
├── 游戏日志路径
├── FFmpeg
├── AI Provider
├── TTS Provider
├── 存储清理
└── 日志与诊断
```

## 11.2 UI 要求

-   深色主题优先，适合游戏用户。
-   工作台必须明确显示"游戏检测、录制、分析、剪辑、审核、发布"各环节状态。
-   长任务显示进度、耗时和取消入口。
-   失败任务显示可理解的错误原因和重试入口。
-   视频预览不应阻塞主界面。
-   审核页面必须支持键盘快捷键，但不能误触批准发布。
-   所有危险操作二次确认。

------------------------------------------------------------------------

# 12. 项目目录结构

建议单仓库 Monorepo，方便 DSH 统一理解和执行。

``` text
battlegrounds-studio/
├── AGENTS.md
├── README.md
├── CHANGELOG.md
├── .gitignore
├── docs/
│   ├── 01-product-requirements.md
│   ├── 02-architecture.md
│   ├── 03-database-design.md
│   ├── 04-api-specification.md
│   ├── 05-game-log-analysis.md
│   ├── 06-video-pipeline.md
│   ├── 07-publish-adapters.md
│   ├── 08-security.md
│   ├── 09-test-plan.md
│   ├── 10-deployment.md
│   └── decisions/
├── apps/
│   └── desktop/
│       ├── src/
│       ├── src-tauri/
│       ├── package.json
│       └── vite.config.ts
├── services/
│   └── local-api/
│       ├── app/
│       │   ├── api/
│       │   ├── core/
│       │   ├── models/
│       │   ├── schemas/
│       │   ├── repositories/
│       │   ├── services/
│       │   ├── workers/
│       │   ├── adapters/
│       │   │   ├── obs/
│       │   │   ├── hearthstone/
│       │   │   ├── video/
│       │   │   ├── ai/
│       │   │   ├── tts/
│       │   │   └── publish/
│       │   └── main.py
│       ├── migrations/
│       ├── tests/
│       ├── pyproject.toml
│       └── alembic.ini
├── agent/
│   ├── capture/
│   ├── game_detection/
│   ├── log_watcher/
│   ├── obs_controller/
│   ├── device/
│   └── tests/
├── shared/
│   ├── contracts/
│   ├── schemas/
│   └── constants/
├── assets/
│   ├── templates/
│   ├── fonts/
│   ├── music/
│   └── effects/
├── scripts/
│   ├── dev-start.ps1
│   ├── dev-stop.ps1
│   ├── check-env.ps1
│   └── package.ps1
├── infra/
│   └── packaging/
└── data/                 # 运行时数据，不提交 Git
```

------------------------------------------------------------------------

# 13. DSH 执行规范（AGENTS.md）

将以下内容写入项目根目录 `AGENTS.md`：

``` markdown
# AGENTS.md

## Project Goal
Build Battlegrounds Studio, a Windows-first local desktop application
that automatically records Hearthstone Battlegrounds games, analyzes
game events, creates full-match and short-form videos, and submits
finished videos for human review before publishing.

## Mandatory Rules
1. Read docs/ before implementing a feature.
2. Do not modify Hearthstone binaries, inject code, hook the game process,
   read process memory, or automate gameplay.
3. Use passive log reading and screen capture only.
4. Never publish without an explicit human approval record.
5. Never store credentials, cookies, or tokens in plaintext.
6. Every business record must be scoped to a profile.
7. Long-running work must run in workers, not in API request handlers.
8. All jobs must be persistent, idempotent where possible, and retry-safe.
9. Use adapters for OBS, game logs, LLM, TTS, FFmpeg, and publishing.
10. Do not invent game facts when logs or visual recognition are uncertain.
11. All AI outputs must be schema-validated.
12. Preserve raw recordings; generated assets must use separate paths.
13. Do not silently delete user files.
14. Do not use unlicensed music or third-party assets.
15. Do not claim Bilibili upload is supported until official permissions
    and an end-to-end test have verified it.

## Development Workflow
1. Inspect repository and existing implementation.
2. Read relevant docs and identify acceptance criteria.
3. Write a short implementation plan.
4. Implement one vertical slice at a time.
5. Add unit and integration tests.
6. Run formatters, linters, type checks, and tests.
7. Update docs and changelog.
8. Report changed files, commands executed, test results, and known gaps.

## Backend
- Python 3.12+
- FastAPI, SQLAlchemy 2, Alembic, Pydantic 2
- pytest
- Type hints required for public functions
- Use dependency injection for adapters
- Avoid global mutable state

## Frontend
- Vue 3, TypeScript, Vite, Pinia
- Strict TypeScript
- Reusable components
- API calls must go through typed service modules
- Loading, empty, error, and success states are required

## Video Processing
- Use FFmpeg/ffprobe subprocesses with timeout and exit-code checks
- Never build shell commands by unsafe string concatenation
- Store render timelines as JSON
- Validate outputs before marking a task successful

## Task Management
- Persist job state in SQLite
- Support retry count, error details, progress, and cancellation
- Use unique idempotency keys
- Do not run duplicate jobs for the same input and output type

## Security
- Bind local API to 127.0.0.1 by default
- Protect OBS WebSocket with authentication
- Keep secrets in OS credential storage
- Validate all paths against configured data roots
- Never log credentials

## Completion Report
For every task, report:
- Summary
- Files changed
- Database/API changes
- Tests run and results
- Manual verification steps
- Known limitations
- Next recommended task
```

------------------------------------------------------------------------

# 14. DSH 分阶段实施计划

建议按可验收的垂直切片开发，不要一次性让 Agent 生成整个项目。

## Phase 0：仓库与环境基线

任务： - 创建 Monorepo。 - 初始化 Vue/Tauri。 - 初始化 FastAPI。 - 配置
SQLite、Alembic。 - 配置 pytest、Vitest、ruff、mypy/pyright、ESLint。 -
建立日志、配置和异常处理规范。 - 编写 Windows 一键启动脚本。

验收： - Windows 11 能启动桌面界面和本地 API。 - API 健康检查正常。 -
数据库能自动迁移。 - 前后端测试可运行。 - 无真实游戏依赖也能启动。

## Phase 1：玩家管理与基础工作台

任务： - Profile CRUD。 - 多玩家数据隔离。 - 配置管理。 -
工作台状态展示。 - WebSocket 事件推送。 - 本地目录初始化。

验收： - 创建至少 3 个玩家资料。 - 不同玩家数据互不可见。 -
重启应用后配置和资料仍存在。

## Phase 2：游戏检测、日志采集与 OBS 录制

任务： - Hearthstone 进程检测。 - 日志目录发现与手动配置。 - Power.log
增量读取。 - 日志解析器接口。 - OBS WebSocket 连接和录制控制。 - session
与 recording 关联。 - 录制故障恢复。

验收： - 连续真实测试 20 局。 - 录像均能正常播放。 - session
与录像对应正确。 - 记录漏录、误录和时间偏移。 -
日志不可用时仍能按降级策略录制。

## Phase 3：对局事件与精彩片段分析

任务： - 统一事件 schema。 - 事件持久化。 - 事件时间轴校准。 -
游戏阶段识别。 - 结果/排名识别（仅限可靠来源）。 - 规则评分引擎。 -
Highlight 时间段生成。 - 人工修正事件和片段的 UI。

验收： - 用真实录像和日志样本建立回归测试集。 -
每个已支持事件有正反例。 - 时间戳误差达到项目设定阈值（初始目标 ±2
秒，无法保证时标低置信度）。 - 评分结果可解释、可配置。 -
未知事件不会导致任务崩溃。

## Phase 4：视频生产引擎

任务： - ffprobe 元数据分析。 - Timeline JSON schema。 -
完整对局视频模板。 - 精彩短视频模板。 - 横屏和竖屏输出。 - ASS 字幕。 -
音频混合。 - 封面模板。 - 任务进度和失败重试。 - 输出质量检测。

验收： - 至少 10 局测试素材可生成完整视频。 -
每局至少能生成一个合格短视频（有合格片段时）。 - 视频和音频正常。 -
片段起止时间可追溯。 - 同一任务重试不会污染原始录像。

## Phase 5：AI 文案与 TTS

任务： - LLM Provider 抽象。 - Prompt 模板版本管理。 -
结构化对局摘要。 - 标题、简介和标签候选。 - 解说稿生成。 - TTS Provider
抽象。 - 语音与时间轴对齐。 - AI 失败时使用规则模板降级。

验收： - AI 不得编造未经事件数据支持的英雄、排名、卡牌或结果。 - JSON
输出通过 schema 校验。 - 断网或 API 失败时基础视频仍能生成。 -
用户可以关闭 AI 解说。

## Phase 6：人工审核中心

任务： - 视频预览。 - 元数据编辑。 - 封面替换。 - 片段调整。 -
批准/退回。 - 审核记录。 - 重新生成指定视频。

验收： - 未批准视频无法创建上传任务。 - 所有审核操作可审计。 -
退回视频可重新编辑。 - 已批准内容发生重大修改后必须重新审核。

## Phase 7：Bilibili 发布适配器

任务： - 调研官方开放平台申请条件。 - 实现官方授权流程（取得权限后）。 -
实现元数据校验。 - 实现上传、状态查询和错误分类。 - 若官方 API
暂不可用，提供人工上传辅助流程。 - 记录远端稿件 ID 和链接。

验收： - 人工批准是上传前置条件。 - 上传失败可安全重试。 -
不会重复创建稿件（若平台支持幂等/查询则使用；否则进入人工核查）。 -
上传成功、审核中、已发布、被退回状态区分清楚。 -
无官方权限时清晰显示"待人工上传"。

## Phase 8：稳定性、打包与试运行

任务： - Windows 安装包。 - 首次运行环境检查。 - OBS/FFmpeg 依赖检查。 -
日志和诊断包导出。 - 数据库备份/恢复。 - 磁盘空间告警。 -
自动清理策略。 - 版本升级策略。 - 20--50 局连续试运行。

验收： - 连续运行 8 小时无任务状态丢失。 - 应用崩溃重启后可恢复任务。 -
不误删原始录像。 - 磁盘不足时停止新任务并告警。 -
可导出诊断信息且不包含密钥。

------------------------------------------------------------------------

# 15. DSH 任务提示词

## 15.1 总控提示词

``` text
你是 Battlegrounds Studio 项目的技术负责人和实现 Agent。

请先完整阅读根目录 AGENTS.md 和 docs/ 中的项目文档。
本项目是 Windows 优先、本地优先的酒馆战棋自动视频生产桌面软件。

用户需求：
- 全自动检测游戏和录制
- 自动分析每局对局
- 自动生产完整对局视频和精彩短视频
- 自动生成标题、简介、字幕、配音和封面
- 人工确认后才允许发布
- 第一版支持同一主机多个玩家 Profile
- 未来预留多设备 Agent 接入

技术约束：
- Tauri 2 + Vue 3 + TypeScript
- Python 3.12+ + FastAPI
- SQLite + SQLAlchemy 2 + Alembic
- OBS WebSocket
- Power.log 被动读取
- FFmpeg/ffprobe
- AI/TTS/平台上传均采用 Adapter

安全约束：
- 不修改游戏二进制
- 不注入、不 Hook、不读游戏进程内存
- 不自动操作游戏
- 不绕过平台风控
- 不在未经人工批准时上传
- 不明文保存密钥

执行方式：
1. 先检查仓库现状，不要覆盖已有工作。
2. 只实施当前指定 Phase，不要越级开发。
3. 先列出实施计划和受影响文件。
4. 完成实现和测试。
5. 更新相关文档。
6. 报告测试结果和未完成项。
7. 遇到平台权限、日志字段或游戏事件无法验证时，明确标注，不得猜测。
```

## 15.2 单阶段任务模板

``` text
请实施 Battlegrounds Studio 的 Phase [编号]：[阶段名称]。

开始前：
1. 阅读 AGENTS.md。
2. 阅读与本阶段相关的 docs。
3. 检查当前代码和测试。
4. 输出本阶段的实现计划、文件变更范围和验收标准。

实施要求：
- 不破坏现有功能。
- 遵循现有架构和类型定义。
- 新增逻辑必须有测试。
- 外部依赖通过 Adapter 隔离。
- 所有任务状态持久化。
- 错误必须可观测、可恢复。
- 不得伪造外部接口成功结果。

完成后：
1. 运行格式化、静态检查和测试。
2. 更新 API/数据库/架构文档。
3. 输出变更文件清单。
4. 输出测试命令和实际结果。
5. 列出仍需人工验证的步骤。
6. 不要自动开始下一个 Phase。
```

## 15.3 Phase 2 专项提示词示例

``` text
实施 Phase 2：游戏检测、日志采集与 OBS 自动录制。

目标：
- 检测 Hearthstone 进程。
- 监控 Power.log。
- 解析最小可验证的对局开始/结束事件。
- 控制 OBS WebSocket 开始和停止录制。
- 将录制文件与 game_session 关联。

必须先建立真实日志样本测试夹具。
先实现日志 watcher 和 parser 的单元测试，再连接 OBS。
OBS 连接失败不能导致 API 崩溃。
日志无法识别对局时允许进程级录制降级，但必须标记 session 置信度。
禁止读取游戏进程内存或注入。

验收：
- 日志增量读取无重复事件。
- 文件轮转后继续读取。
- OBS 状态可查询。
- 开始/停止录制幂等。
- session 与 recording 关联正确。
- 断线和重启后状态可恢复。
```

## 15.4 Phase 4 专项提示词示例

``` text
实施 Phase 4：视频生产引擎。

先定义并测试 Timeline JSON schema。
实现完整视频和精彩短视频两种模板。
使用 FFmpeg/ffprobe 子进程，不在 API 请求线程执行渲染。
所有任务必须持久化进度、日志和错误。
渲染输出写入临时文件，校验成功后原子移动到正式目录。
禁止覆盖原始录像。
生成横屏和竖屏两类短视频布局。
为每个视频生成缩略图和质量检测报告。

验收：
- 测试素材可以重复渲染。
- 音视频流正常。
- 片段起止点符合 timeline。
- 渲染失败不会留下被标记为成功的成品。
- 相同输入任务不会重复并发渲染。
```

------------------------------------------------------------------------

# 16. 测试策略

## 16.1 测试层次

  测试层次     重点
  ------------ -----------------------------------
  单元测试     日志解析、评分、时间轴、路径校验
  集成测试     SQLite、任务队列、OBS Adapter
  视频测试     FFmpeg 输出、音频、字幕、时长
  UI 测试      玩家管理、审核、发布流程
  故障测试     OBS 断线、AI 超时、磁盘不足
  回归测试     新版本日志格式、卡牌/游戏版本变化
  端到端测试   游戏开始到视频进入审核队列

## 16.2 必须覆盖的异常场景

-   游戏启动但没有开始对局。
-   游戏异常退出。
-   日志文件被轮转或清空。
-   OBS 未安装或未启动。
-   OBS 录制过程中断开。
-   磁盘空间不足。
-   FFmpeg 不存在。
-   视频编码器不可用。
-   AI API 超时或返回非法 JSON。
-   TTS 服务失败。
-   用户删除正在处理的文件。
-   同一对局重复触发结束事件。
-   用户在渲染过程中退出应用。
-   用户在审核后修改视频元数据。
-   上传成功但客户端未收到响应。
-   多玩家任务并发时发生文件路径冲突。

## 16.3 关键质量指标

首轮试运行记录以下指标，不要在缺少样本时承诺准确率：

-   游戏检测准确率。
-   对局开始/结束识别准确率。
-   录像完整率。
-   录像与对局关联正确率。
-   事件时间轴误差。
-   精彩片段人工认可率。
-   视频渲染成功率。
-   平均单局处理耗时。
-   每小时视频处理资源占用。
-   上传成功率。
-   人工审核通过率。

------------------------------------------------------------------------

# 17. 部署与运行

## 17.1 开发环境

建议 Windows 11 开发机安装：

-   Git
-   Python 3.12+
-   Node.js LTS
-   pnpm
-   Rust stable
-   Visual Studio Build Tools（Tauri Windows 构建依赖）
-   OBS Studio 28+
-   FFmpeg（含 ffprobe）
-   VS Code 或其他 IDE

## 17.2 开发启动

开发阶段提供：

``` powershell
.\scripts\check-env.ps1
.\scripts\dev-start.ps1
```

启动后： - 前端开发服务器运行。 - FastAPI 本地服务运行。 - Capture Agent
运行。 - Worker 运行。 - OBS 可由用户手动启动或由应用按设置启动。

## 17.3 生产运行

最终打包为 Windows 安装包： - Tauri 桌面程序。 - Python 服务/Agent
可采用 PyInstaller 或独立运行时打包。 - FFmpeg
可采用用户指定路径或合规分发的固定版本。 - OBS
建议作为独立安装依赖，首次运行检查是否存在。 -
所有数据保存在用户指定的数据目录。 - 提供导入/导出配置和数据库备份功能。

------------------------------------------------------------------------

# 18. 风险与应对

  ------------------------------------------------------------------------------------
  风险                    影响                    应对
  ----------------------- ----------------------- ------------------------------------
  游戏日志字段变化        事件解析失效            Parser
                                                  版本化、样本回归测试、未知事件降级

  日志缺少部分战棋信息    无法准确评分            视觉辅助、人工修正、低置信度处理

  游戏更新改变画面        OCR/视觉识别失效        模板版本化、视觉模块可关闭

  OBS 录制失败            丢失录像                状态检查、断线告警、备用录制策略

  长视频占用磁盘          磁盘耗尽                配额、清理策略、磁盘预警

  AI 输出不可靠           标题/解说错误           结构化事实输入、schema 校验、审核

  音乐版权问题            视频下架/投诉           授权素材库、许可记录

  Bilibili API 权限限制   无法自动上传            官方申请 + 人工上传降级

  多玩家数据混淆          隐私/归属错误           profile_id 强制隔离、测试

  平台风控                账号异常                官方接口、人工确认、不绕过限制
  ------------------------------------------------------------------------------------

------------------------------------------------------------------------

# 19. 参考资料

以下资料供 DSH 在实现前核对，具体接口和政策以官方最新文档为准：

1.  OBS WebSocket 官方项目：https://github.com/obsproject/obs-websocket
2.  OBS Remote Control
    Guide：https://obsproject.com/kb/remote-control-guide
3.  HearthSim Game State
    Protocol：https://hearthsim.info/docs/gamestate-protocol/
4.  Hearthstone 日志解析参考：https://github.com/HearthSim/python-hslog
5.  Bilibili 开放平台文档：https://open.bilibili.com/doc/
6.  Tauri 官方文档：https://v2.tauri.app/
7.  FastAPI 官方文档：https://fastapi.tiangolo.com/
8.  FFmpeg 官方文档：https://ffmpeg.org/documentation.html

说明： - OBS 28+ 已内置 obs-websocket，仍需配置认证。 - Hearthstone
日志属于非稳定的游戏实现细节，必须使用真实版本样本验证。 -
读取日志与修改/注入游戏进程是不同风险类别；本项目只采用被动采集。 -
Bilibili
官方开放平台的应用认证、权限和稿件分发资格必须在开发时核实，不能把社区脚本当作官方接口。

------------------------------------------------------------------------

# 20. 最终交付物清单

DSH 完成项目后必须交付：

1.  可运行的 Windows 桌面应用。
2.  Vue 3 + TypeScript 前端源码。
3.  FastAPI 服务源码。
4.  Capture Agent 源码。
5.  OBS 控制模块。
6.  Hearthstone 日志采集和解析模块。
7.  游戏事件与精彩片段分析模块。
8.  FFmpeg 视频生产模块。
9.  LLM/TTS Provider Adapter。
10. 人工审核中心。
11. Bilibili 发布适配器或明确的人工上传降级流程。
12. SQLite 数据库模型与迁移。
13. 单元、集成和端到端测试。
14. Windows 安装包和运行脚本。
15. 用户使用手册。
16. 开发部署手册。
17. 故障排查手册。
18. API 文档。
19. 数据备份与恢复说明。
20. 已知限制与后续路线图。

## 最终验收标准

项目不能仅以"代码写完"作为完成标准。必须至少完成：

-   Windows 11 实机安装和启动。
-   真实酒馆战棋对局录制测试。
-   真实日志样本解析测试。
-   完整对局视频生成。
-   精彩短视频生成。
-   AI 文案/配音可选流程。
-   人工审核闭环。
-   发布流程或人工上传降级流程。
-   多玩家 Profile 隔离测试。
-   应用异常退出后的任务恢复测试。
-   20--50 局真实试运行并形成质量报告。

**建议的开发顺序：Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 →
Phase 5 → Phase 6 → Phase 7 → Phase 8。每个 Phase
验收通过后再进入下一阶段。**
