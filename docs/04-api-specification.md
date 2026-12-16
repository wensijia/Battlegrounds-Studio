> **中文** · [English](04-api-specification.en.md)

# 04 — API 规范

基础 URL：`http://127.0.0.1:8787/api/v1`。OpenAPI：`/docs`，schema：
`/openapi.json`。所有端点仅限本地，默认绑定到回环地址。

## 信封与错误

成功响应直接返回资源本身。错误始终使用以下格式：

```json
{
  "error": {
    "code": "PROFILE_NAME_TAKEN",
    "message": "A profile with that name already exists",
    "details": null
  },
  "request_id": "req_ab12cd34ef56"
}
```

`X-Request-ID` 会在每个响应中回显，并包含在错误响应体里。常见错误码：`NOT_FOUND`
（404）、`PROFILE_NAME_TAKEN`（409）、`PROFILE_LIMIT_REACHED`（409）、
`NO_ACTIVE_PROFILE`（404）、`VALIDATION_ERROR`（422）、`PATH_OUTSIDE_DATA_ROOT`
（400）、`UNAVAILABLE`（503）、`INTERNAL_ERROR`（500）。

`422` 响应体包含来自 pydantic 的 `details.errors`。桌面客户端会把网络故障映射为
`API_UNREACHABLE`。

## 健康与元数据

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | `status`、`version`、`time`、`database`、`data_root`、`agent_running`、`obs_mode` |
| GET | `/system/directories` | 数据根目录以及文件夹行：key、path、exists、files、bytes |
| GET | `/system/browse?path=&extensions=` | 只读目录列表，供本机文件选择器使用；返回 `{path, parent, directories, files}` |
| GET | `/system/drives` | 枚举本机驱动器（Windows 盘符）；返回 `{drives: [{name, path, label, kind}]}` |

`/system/browse` 的 `path` 默认为当前用户主目录，必须是绝对路径；传入文件路径时列出其父目录。
`extensions` 为逗号分隔的后缀列表（可省略点号），缺省时按音频后缀过滤；目录始终列出。
`/system/drives` 的 `kind` 为 `fixed`、`removable`、`network`、`cdrom`、`ramdisk` 或
`unknown`；卷标读取失败时 `label` 为空字符串，非 Windows 环境返回空列表。

## 档案

| 方法 | 路径 | 请求体 / 说明 |
| --- | --- | --- |
| GET | `/profiles` | `{items, active_profile_id, max_profiles}` |
| POST | `/profiles` | `{display_name}` → 201；第一个档案会成为活动档案；最多 8 个 |
| GET | `/profiles/{id}` | |
| PATCH | `/profiles/{id}` | `{display_name?}` |
| POST | `/profiles/{id}/activate` | 激活并返回该档案 |
| DELETE | `/profiles/{id}` | 软删除；录像会保留 |

名称会去除首尾空白，长度 1–80 个字符，在存续档案中不区分大小写唯一。删除活动档案时，
如果还有其他存续档案，会激活其中一个。

## 配置

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/config` | `{values, defaults, editable, environment, data_root, obs_mode, agent_enabled}` |
| PATCH | `/config` | 扁平对象；只修改提供的键 |

可编辑的键与默认值：

```json
{
  "capture_auto_record": true,
  "capture_fallback_record": true,
  "capture_fallback_seconds": 20,
  "capture_poll_seconds": 2,
  "capture_post_game_delay_seconds": 3.0,
  "capture_log_dir": null,
  "privacy_keep_raw_lines": false,
  "ui_theme": "dark"
}
```

`capture_log_dir` 必须是已存在的绝对目录；否则 API 返回 400 `PATH_OUTSIDE_DATA_ROOT`
（该错误码也复用于外部路径校验）。修改它会触发日志源重新扫描，并发出 `config.updated`
事件。

`capture_post_game_delay_seconds` 取值 0.5–30 秒，默认 3.0 秒。`GAME_ENDED` 表示
结算动画已开始，录制器在该延迟后自动停止，不再等待 `LoadingScreen.log` 场景卸载
或玩家点击结束结算。

## 仪表盘

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/dashboard` | profile、profiles_total、stats、代理状态、磁盘占用、最近的对局/录像、警告 |

警告是便于人阅读的字符串：没有档案、代理被禁用/未运行、OBS 未连接、缺少 Power.log。

## 对局

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/sessions?limit=25&offset=0&status=` | 数组；总数在 `X-Total-Count` 中；限定为活动档案 |
| GET | `/sessions/{id}` | 额外包含 `recording`、`event_counts`、`highlights` |
| GET | `/sessions/{id}/events` | 有序的 `GameEventOut[]` |
| DELETE | `/sessions/{id}?delete_files=false` | 软删除该对局；可选 `delete_files=true` 仅移除已定稿的录像文件 |
| POST | `/sessions/batch-delete` | 请求体 `{session_ids, delete_files}`；批量软删除活动档案可见的对局，重试安全 |

属于其他档案的对局返回 404，绝不返回其他档案的数据。

批量删除的 `session_ids` 必须是 1–200 个非空字符串；服务端会去掉首尾空白并去重。
响应包含 `message`、`requested`、`deleted`、`deleted_ids`、`missing_ids`、
`files_deleted` 和 `file_errors`。未知、已软删除或属于其他档案的 ID 会列入
`missing_ids`，不会导致请求失败。`delete_files` 默认为 `false`；只有显式设为
`true` 时，才会移除已选对局对应录像的定稿输出文件（没有输出路径时使用源路径），
共享路径只删除一次。部分文件删除失败时对局记录仍会隐藏，错误写入 `file_errors`。

## 分析

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/sessions/{id}/analysis` | 对局、最新的 `analysis_run`、片段、摘要 |
| GET | `/sessions/{id}/timeline` | 带 `recording_time_ms`、`is_key`、`evidence_level`、`verification_status`、`raw_reference` 的事件 |
| GET | `/sessions/{id}/highlights` | 该对局的候选片段 |
| POST | `/sessions/{id}/analyze` | 请求体 `{force}`；手动触发，未强制时幂等 |
| GET | `/analysis/runs/{run_id}` | 持久化的运行状态、统计与错误 |
| GET | `/analysis/rules` | 当前的评分权重与片段选项 |
| GET | `/events/{id}` | 单个事件；若保留了原始行则一并返回 |
| PATCH | `/highlights/{id}` | `{start_ms, end_ms, status}`；会限制在录像边界内 |

分析绝不会修改原始录像。事件通过对局所属的档案进行范围限定；跨档案的 ID 返回 404。

## 诊断

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/logs?limit=300&level=ERROR&q=` | JSON 格式 `app.log` 的尾部；最新在前；`level` 取值为 `INFO`、`WARNING` 或 `ERROR` |

## 视频

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/videos/tasks` | `{session_id, task_type, orientation, template_id?, highlight_id?, bgm_paths?, time_splice?, force?}`；`bgm_paths` 最多两条绝对路径，`time_splice` 仅用于启用时间段拼接的完整对局模板，幂等创建渲染任务 |
| GET | `/videos/tasks?session_id=` | 当前档案的任务列表；包含进度、状态与错误 |
| GET | `/videos/tasks/{id}` | 单个任务 |
| POST | `/videos/tasks/{id}/retry` | 将 `FAILED`/`CANCELLED` 重新排队；不修改原始录像 |
| POST | `/videos/tasks/{id}/cancel` | 请求取消排队/运行中的任务 |
| GET | `/videos/templates` | 内置模板与当前档案覆盖的摘要；每项含 `builtin` 与 `is_override` |
| GET | `/videos/templates/{id}` | 完整模板配置与 `is_override` |
| PUT | `/videos/templates/{id}` | 保存通过 schema 校验的档案级配置；id 可与内置模板相同，也可创建新模板 |
| DELETE | `/videos/templates/{id}` | 删除档案级配置；同名内置模板存在时回退到内置默认值 |
| GET | `/videos/assets?session_id=` | 已通过 QC 的成片 |
| GET | `/videos/assets/{id}` | 成片元数据与质量报告 |
| GET | `/videos/assets/{id}/file` | `FileResponse` 成片文件 |
| GET | `/videos/assets/{id}/cover` | 封面 PNG |
| DELETE | `/videos/assets/{id}?delete_files=` | 删除成片记录；`delete_files=true` 时同时删除 `data/videos`、`data/covers` 下的文件 |
| GET | `/sessions/{id}/playback-plan?template_id=` | 已保存的变速规划、`stale` 与模板版本 |
| POST | `/sessions/{id}/playback-plan` | 按当前模板配置计算并保存规划；只接受 `template_id` |
| PUT | `/sessions/{id}/playback-plan` | 保存人工改速/原速锁定后的完整分段并重算输出时间 |

`task_type` 为 `FULL_MATCH` 或 `SHORT`；`orientation` 为 `LANDSCAPE` 或 `PORTRAIT`。
完整对局固定横屏，默认使用 `battlegrounds_full_replay`；可在模板管理中保存自定义
横屏模板，并在创建任务时通过 `template_id` 选择。竖屏只用于高光短片。
模板配置会校验音频、片尾与品牌图片路径（必须是存在的绝对路径），失败返回
`422` 与 `AUDIO_TRACK_MISSING`、`OUTRO_ASSET_MISSING` 等错误码；schema 校验失败
返回 `422 VALIDATION_ERROR`，路径 id 与请求体 `id` 不一致返回
`TEMPLATE_ID_MISMATCH`。片尾 `outro.enabled=false` 时不校验其素材路径，也不生成
片尾分段；`outro.mode="none"` 仍按不生成片尾兼容处理。模板 `cover` 段控制封面
生成与样式（标题/副标题覆盖、显示项与颜色）；`cover.enabled=false` 时不生成封面，
成片的 `cover_path` 为空。`DELETE` 仅删除当前档案的配置，不删除内置模板文件，
返回 `{"message": str, "reverted_to_builtin": bool}`。渲染在临时目录进行，
通过 ffprobe 与 EBU R128（-14 LUFS / -1 dBTP）检查后才移动到 `data/videos`。
BGM 文件在渲染请求中通过 `bgm_paths` 选择，不写入模板；路径同样校验存在性与
音频后缀，并参与幂等键。模板 `audio.tracks` 中的 BGM 轨只提供音量、淡入淡出与
闪避参数。

模板 `time_splice` 配置（`enabled`、`max_segments`、`default_gap_mode`、
`default_gap_speed`）经模板摘要返回 `time_splice_enabled` 等字段。启用后
`POST /videos/tasks` 的完整对局请求必须携带
`time_splice: {ranges: [{start_ms, end_ms}], gaps?, gap_mode?, gap_speed?}`：
`ranges` 为要原速保留的至少一个时间段，重叠或相邻区间合并后不得超过模板的
`max_segments`（1–16），且必须落在录像时长内、`end_ms` 大于 `start_ms`。
当前请求格式通过 `gaps` 为每个未保留间隙指定
`{start_ms, end_ms, mode: "FAST_FORWARD" | "REMOVE", speed?}`，必须按源时间顺序
逐一列出由 `ranges` 推导出的全部间隙（含首个保留段之前、保留段之间和最后一个保留段
至录像结尾）。快进间隙的 `speed` 为 1.1–8.0，缺省时先取顶层 `gap_speed`，否则用
模板 `default_gap_speed`；`REMOVE` 间隙不需要倍速。未传 `gaps` 的旧请求保留兼容，
所有间隙都使用顶层 `gap_mode` / `gap_speed`，两者缺省时用模板默认值。`gaps` 的
区间边界、顺序或数量与保留段不一一对应时返回 `TIME_SPLICE_GAP_INVALID`。
高光短片不可使用时间拼接。缺少选段返回
`TIME_SPLICE_REQUIRED`，模板未启用却携带选段返回 `TIME_SPLICE_DISABLED`，短片携带
选段返回 `TIME_SPLICE_NOT_SUPPORTED`；区间或倍速越界分别返回
`TIME_SPLICE_RANGE_INVALID` / `TIME_SPLICE_SPEED_INVALID`。选段与生成的规划写入任务
并参与幂等键，原始录像只读。

删除成片默认只移除 `VideoAsset` 记录（保留文件，可通过关闭弹窗复选框实现）。
`delete_files=true` 时仅删除位于 `data/videos` 与 `data/covers` 下的文件；其他路径
不会被删除，而是逐条记录在响应的 `file_errors` 中，响应形如
`{"message": str, "files_deleted": int, "file_errors": [str]}`。

变速规划完全由模板 `speed` 配置决定：`POST` 不接受临时策略/目标覆盖；`PUT` 仅
允许逐段修改速度与锁定，边界、类型与受保护状态不可变，越界返回
`422 PLAYBACK_SEGMENT_INVALID`。规划 `strategy` 为 `CONTENT_FIRST` /
`TARGET_DURATION`（分段变速）或 `UNIFORM_SPEED`（整体变速）；整体变速生成单个
BODY 分段，不使用事件保护与目标时长求解。模板改动后 `GET` 返回 `stale=true`，界面需重新
生成。创建完整对局任务时自动使用已保存规划（没有则即时计算并保存）；规划内容、
模板配置与 BGM 路径均参与幂等键，模板改动或改速后重新触发生成会创建新任务。
前端视频库提供显式“重新渲染”，会以 `force=true` 创建新任务并保留旧成片。
目标时长无法满足时 `reachable=false`，`warnings` 给出实际预计时长与原因，
不删除任何游戏过程。

## 录像

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/recordings` | 仅活动档案 |
| GET | `/recordings/{id}` | |
| GET | `/recordings/{id}/file` | `FileResponse`，正确的媒体类型，支持 Range 请求 |

仅提供已配置数据根目录内的路径。文件缺失时返回 404 信封，而不是目录列表。

## 采集代理

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/status` | running、state、进程检测、OBS 块、log_source 块、tools 块（ffmpeg/ffprobe 解析路径与 `missing` 列表） |
| POST | `/agent/start` | 当代理被配置禁用时返回 409 |
| POST | `/agent/stop` | 停止循环；活动对局会被收尾 |
| POST | `/agent/rescan` | 使日志文件夹缓存失效 |
| GET | `/agent/log-sources` | 当前选择以及排序后的候选 |
| POST | `/agent/log-sources/validate` | `{path}` → exists/has_power_log/message |
| PUT | `/agent/obs/password` | `{password}` 使用 DPAPI 存储；空值表示清除；该值永不返回 |
| POST | `/agent/obs/test` | 真实连接测试；模拟模式会报告 `mock: true` |

代理状态：`DISABLED`、`STARTING`、`WAITING_FOR_PROFILE`、`WAITING_FOR_GAME`、
`GAME_DETECTED`、`RECORDING`、`FINALIZING`、`ERROR`、`STOPPED`。
日志状态：`UNKNOWN`、`OK`、`MISSING`、`NOT_CONFIGURED`、`READ_ERROR`、
`ROTATED`。

## WebSocket

`ws://127.0.0.1:8787/api/v1/ws`

连接时服务器发送：

```json
{"type": "ws.ready", "payload": {"recent": [], "agent_state": "WAITING_FOR_GAME"}}
```

随后它以 `{id, type, payload, ts}` 转发事件。每静默 20 秒，它会发送
`{"type": "ws.ping"}`；客户端会忽略 ping。事件类型：`agent.started`、
`agent.stopped`、`session.started`、`session.ended`、`recording.started`、
`recording.failed`、`recording.verified`、`log.rotated`、`config.updated`、
`profile.activated`、`profile.deleted`。

该套接字是通知通道，不是事实来源。重连后，客户端必须重新拉取 REST 状态。对于消费
过慢的客户端，事件总线会丢弃事件，而不是阻塞采集循环。

## 限制

- 请求体是小型 JSON 文档；阶段 0–2 没有文件上传。
- 录像文件从磁盘流式读取，绝不缓冲到内存。
- API 只信任自身的档案范围；由于绑定在 `127.0.0.1`，没有多用户鉴权。不要把它暴露
  在局域网接口上。
