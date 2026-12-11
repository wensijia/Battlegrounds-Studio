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
| FFmpeg 高光片段/全场渲染 | **未实现** | 阶段 3+ |
| 时间线 JSON 编排 | **未实现** | 阶段 3+ |
| 缩略图/封面 | **未实现** | 阶段 3+ |
| LLM 解说 / TTS | **未实现** | 后续阶段 |

不要把渲染出的视频、高光片段识别或配音描述为已经可用。

## 录像流程

1. `CaptureAgent` 创建一条 `game_session` 记录。
2. `Recorder.start(session_id)` 从 DPAPI 读取 OBS 密码（密钥名
   `obs.websocket_password`），建立连接，校验预期场景，然后调用
   `StartRecord`。
3. 创建一条 `recording` 记录，`status=RECORDING`，一旦知晓 OBS 源路径便
   一并写入。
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

## 未来的渲染设计（尚未构建）

当渲染功能实现时，必须遵循项目规则：

- 将渲染时间线以 JSON 保存（源入/出点、叠加层、字幕）。
- 构建 FFmpeg 参数数组，绝不使用 shell 拼接字符串。
- 运行 FFmpeg/ffprobe 时设置超时并检查退出码。
- 将生成资产写入 `data/videos`（绝不覆盖原始录像）。
- 在将任务标记为 `COMPLETED` 之前校验时长/分辨率/编码。
- 将任务状态持久化到 `video_task`，包含进度、重试次数和错误详情。
- 使用幂等键，确保同一对局/类型不会渲染两次。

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
