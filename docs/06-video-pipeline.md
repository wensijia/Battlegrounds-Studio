> **中文** · [English](06-video-pipeline.en.md)

# 06 — 视频流水线

## 当前已具备的能力

| 能力 | 状态 | 实现 |
| --- | --- | --- |
| 启动/停止 OBS 录像 | 已实现 | `app/agent/obs.py`（obs-websocket 5.x） |
| 连接测试与错误上报 | 已实现 | `Recorder.test_connection()`、`ObsWebSocketClient` |
| 供开发使用的模拟录像 | 已实现，仅显式启用 | `BGS_OBS__MODE=mock`、`MockObsClient` |
| 探测录像元数据 | 已实现 | `app/agent/media.py:probe_video`（通过 ffprobe） |
| 将录像关联到对局 | 已实现 | `recording.session_id` 唯一，UI 播放器 |
| FFmpeg 高光片段/全场渲染 | 已实现 | `app/video/ffmpeg.py` |
| 时间线 JSON 编排 | 已实现 | `app/video/timeline.py`、`templates.py` |
| 缩略图/封面 | 已实现 | `app/video/cover.py` |
| 质量检查/任务队列 | 已实现 | `app/video/qc.py`、`service.py` |
| LLM 解说 / TTS | **未实现** | 后续阶段 |

渲染与封面已实现；不要把 LLM 解说、TTS 或发布描述为已经可用。

## 录像流程

1. `CaptureAgent` 在 `GAME_STARTED` 创建一条 `game_session` 记录和待启动的
   `recording`。日志模式下不立即录制英雄选择阶段。
2. 首个实时、非快照 `MINION_PURCHASED` 到达后，`Recorder.start(session_id)`
   从 DPAPI 读取 OBS 密码（密钥名 `obs.websocket_password`），建立连接，
   校验预期场景，然后调用 `StartRecord`。无日志的回退模式仍立即启动录制。
3. `recording` 记录切到 `status=RECORDING`，并写入录制起点；分析时间轴会忽略
   起点之前没有画面的事件。
4. `GAME_ENDED`（或进程退出 / 日志轮转）触发 `Recorder.stop()`；OBS 在
   `StopRecord` 响应中返回输出路径。
5. `probe_video()` 用 ffprobe 读取时长、大小、编码、分辨率和帧率。
6. 该记录变为 `COMPLETED`；对局的 `recording_status` 随之更新，并发布
   `session.ended` 事件。

如果 OBS 不可用，录像会变为 `UNAVAILABLE` 或 `FAILED` 并附带错误信息；
对局仍会关闭。录像失败绝不会阻塞下一局游戏。

## OBS 适配器细节

- 协议：obs-websocket 5.x，通过 `ws://host:port`（默认 `4455`）。
- 认证：SHA-256 挑战响应；密码永不写入日志。
- 超时：连接 3 秒，请求 8 秒，停止 20 秒（可在 `ObsSettings` 中配置）。
- 请求 ID 通过 future 关联；断连时会拒绝所有待处理请求，而不是让它们一直
  挂起。
- `mode=auto` 会尝试真实连接，失败时报告 `disconnected`。它**绝不会**静默
  切换到模拟录像。
- `mode=mock` 需显式启用，并在 UI 和 `recording.source` 中明显标注
  `MOCK`。
- `mode=real` 绝不创建模拟文件。

适配器是一个接缝：未来新增 OBS 版本时，无需改动采集代理或 API。

## 模拟录像器

`MockObsClient` 在录像停止时用 FFmpeg 渲染一段简短的 `testsrc2` 片段
（1280×720，H.264，30 fps）。它的存在是为了让“对局 → 录像 → UI”整条链路
能在没有 OBS 的机器上跑通。模拟文件是真实可播放的 MP4，存放在
`data/recordings/<session_id>/` 下。

模拟模式不是回退方案。它只能通过配置选择，并且 UI 会显示 `MOCK` 徽标，
因此演示内容绝不会被误认为是真实采集。

## 视频渲染（阶段 4，模板化）

- **默认模板**：`battlegrounds_full_replay`（完整对局录播）。模板定义在
  `services/local-api/templates/battlegrounds_full_replay.json`，时长、颜色、
  字体、音轨与编码参数都不硬编码在 FFmpeg 命令或业务代码中；同一档案可通过
  `PUT /api/v1/videos/templates/{id}` 保存覆盖配置（校验通过后才落库）。
  应用内“模板管理”页可新建、编辑或删除档案级模板，生成完整对局时选择使用；
  内置模板仍为默认值。
- **成片结构**：开场包装（默认 4.5 秒）→ 变速后的对局主体（固定机位、全屏 16:9、
  保留游戏原生 UI）→ 互动引导（默认 1.5 秒）→ 片尾（默认 5.5 秒，项目自有品牌卡
  或用户提供的图片/视频）→ 结束渐隐。所有时长来自模板。
- **开场与互动卡**：Pillow 在游戏画面上叠加可配置文字（字体、字号、颜色、
  粗描边、投影、行距、字距、透明度、位置），文字层用 FFmpeg `fade`
  （alpha）独立淡入淡出；品牌图片可选。默认粉色为 `#FF7AC8`。
- **分段变速（Speed Planning Engine）**：读取 Phase 3 事件时间轴，把完整录像切成
  连续、无空洞的分段，按类型应用不同倍速：关键招募 1.0x、普通招募 2.0x、
  长时间思考 3.0x、无操作等待 5.0x、战斗与终局固定 1.0x、战斗结算 1.0–1.5x。
  购买/出售/刷新/三连/奖励候选/战斗/终局等事件默认受保护，并在前后保留可配置的
  上下文缓冲；`DIRECT/OBSERVED` 事件才作为保护依据，`INFERRED` 仅辅助，`UNKNOWN`
  不作为事实。目标时长策略只会调整未保护段的速度，不会删除任何游戏过程；达不到
  目标时返回实际预计时长与原因。
- **整体变速**：内置模板默认启用整体变速（`speed.uniform.enabled=true`，默认 2.0x）。
  模板 `speed.uniform.enabled` 与分段变速互斥。启用后整局游戏主体只生成
  一个 BODY 分段，按 `speed.uniform.speed` 匀速播放，不读取事件类型、不求解目标
  时长，也不删除任何游戏过程；开场与互动/片尾时长保持不变。游戏原声仍按同一倍速
  使用 `atempo` 与降音量/静音规则，BGM 仍按成片绝对时间轴播放。
- **主体**：始终使用完整录像，不删除招募阶段、对手回合或结算画面；只做分段裁剪、
  缩放、补边、变速、帧率与编码转换。原始录像永远只读。变速后的源区间、输出区间
  与映射表写入 `timeline_json`，并支持人工改速、原速锁定与重新渲染。
- **HUD**：低存在感的玩家昵称、日期、对局编号和品牌水印，默认右上角、0.5
  透明度，可整体关闭。
- **音频**：独立音轨（游戏原声、BGM A、BGM B、AI 配音预留），每轨独立音量、
  起止时间与淡入淡出；多条 BGM 交叠即实现切换；`sidechaincompress` 用游戏
  原声触发 BGM 降低，实现人声优先。BGM 文件不在模板中选择，而是在触发渲染时
  通过 `bgm_paths` 传入；模板只保存音轨参数。默认关闭 AI 配音与 BGM。若所有音轨
  都关闭，成片输出静音 AAC 音轨并跳过 `loudnorm`，QC 将这种情况标记为预期静音。
  游戏原声与视频使用同一分段 `atempo` 保音高变速并同步拼接；≥3x 降 6 dB、
  ≥5x 静音（可配）。BGM 按成片绝对时间轴播放，不随视频倍速变化。
  AAC 默认 256 kbps：192 kbps 在密集游戏音效上量化误差较大，编码后真峰值会明显
  高于编码前。
- **响度**：先执行一次纯音频混音测量，再用 `loudnorm` 的线性模式归一化到
  -14 LUFS、真峰值不高于 -1 dBTP；LRA 只作为参考，不强制压缩。`loudnorm`
  之后串接 `alimiter`（限幅点比目标真峰值低 1.5 dB，`level=false`），抵消 AAC
  编码与重采样的峰值过冲，否则成片可能在真峰值检查中超标。
- **输出**：MP4 / H.264 / 30fps；优先 `h264_nvenc`，探测或运行失败自动回退
  `libx264`；码率按输出高度缩放，1080p 目标 10 Mbps、上限 12 Mbps。输出分辨率
  按源素材判定，不把 720p/360p 素材伪装成 1080p（除非模板显式开启
  `allow_upscale`）。
- **字幕**：高光短片继续使用 ASS 事件字幕；完整对局模板默认不叠加事件字幕，
  避免遮挡游戏画面。
- **封面**：Pillow 生成 PNG 封面，包含标题、英雄、排名、时长与证据说明。
- **任务**：`video_task` 持久化模板 id、模板配置哈希、幂等键、进度、重试、取消与错误；
  模板或规划变化会创建新任务，视频库可显式“重新渲染”并保留旧成片；渲染
  写入 `data/run/render/<task_id>`，通过 ffprobe 与 EBU R128 检查后才
  `os.replace` 到 `data/videos`。滤镜图超过 16,000 字符时写入
  `filter_complex.txt` 并用 `-filter_complex_script` 传入，避免 Windows 命令行
  长度上限（32,767）；响度测量图同样处理。
- **质量检查**：时长、分辨率、视频流、音频流、采样率、AAC、文件大小、帧率、
  综合响度与真峰值；结果写入 `video_asset.quality_report_json`，状态为
  `PASS`/`WARN`/`FAIL`。
- **智能静止检测**：尚未实现画面级静止/静音检测。变速引擎用“关键事件之间的空档”
  推断思考与等待区间（12s/30s 阈值可配），这是启发式而不是事实识别；后续可在不
  删除内容的前提下提供静止区间建议列表。

允许从对局详情生成完整对局，或在分析页为候选片段生成高光短片；竖屏只用于
高光短片。分析页提供变速时间轴预览、当前规划模式、逐段改速与原速锁定；模板管理
提供互斥的分段/整体变速开关、目标时长或整体倍速、策略与各阶段默认倍速。
阶段 4 不包含 LLM 解说或 TTS。

## 存储布局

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
