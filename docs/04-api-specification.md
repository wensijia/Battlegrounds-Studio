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
  "capture_post_game_max_wait_seconds": 60,
  "capture_log_dir": null,
  "privacy_keep_raw_lines": false,
  "ui_theme": "dark"
}
```

`capture_log_dir` 必须是已存在的绝对目录；否则 API 返回 400 `PATH_OUTSIDE_DATA_ROOT`
（该错误码也复用于外部路径校验）。修改它会触发日志源重新扫描，并发出 `config.updated`
事件。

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

属于其他档案的对局返回 404，绝不返回其他档案的数据。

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
| POST | `/videos/tasks` | `{session_id, task_type, orientation, highlight_id?, force?}`；幂等创建渲染任务 |
| GET | `/videos/tasks?session_id=` | 当前档案的任务列表；包含进度、状态与错误 |
| GET | `/videos/tasks/{id}` | 单个任务 |
| POST | `/videos/tasks/{id}/retry` | 将 `FAILED`/`CANCELLED` 重新排队；不修改原始录像 |
| POST | `/videos/tasks/{id}/cancel` | 请求取消排队/运行中的任务 |
| GET | `/videos/assets?session_id=` | 已通过 QC 的成片 |
| GET | `/videos/assets/{id}` | 成片元数据与质量报告 |
| GET | `/videos/assets/{id}/file` | `FileResponse` 成片文件 |
| GET | `/videos/assets/{id}/cover` | 封面 PNG |

`task_type` 为 `FULL_MATCH` 或 `SHORT`；`orientation` 为 `LANDSCAPE` 或 `PORTRAIT`。
渲染在临时目录进行，通过 ffprobe 质量检查后才移动到 `data/videos`。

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
| GET | `/agent/status` | running、state、进程检测、OBS 块、log_source 块 |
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
`recording.failed`、`log.rotated`、`config.updated`、`profile.activated`、
`profile.deleted`。

该套接字是通知通道，不是事实来源。重连后，客户端必须重新拉取 REST 状态。对于消费
过慢的客户端，事件总线会丢弃事件，而不是阻塞采集循环。

## 限制

- 请求体是小型 JSON 文档；阶段 0–2 没有文件上传。
- 录像文件从磁盘流式读取，绝不缓冲到内存。
- API 只信任自身的档案范围；由于绑定在 `127.0.0.1`，没有多用户鉴权。不要把它暴露
  在局域网接口上。
