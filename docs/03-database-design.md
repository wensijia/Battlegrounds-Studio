> **中文** · [English](03-database-design.en.md)

# 03 — 数据库设计

SQLite，单一数据库位于 `<data_root>/battlegrounds.db`。使用 SQLAlchemy 2 声明式模型、
Alembic 迁移、WAL 模式，启用外键，忙等待超时为 5 秒。时间戳以无时区的 UTC 存储，
并由 `UTCDateTime` 类型装饰器在返回时附加时区信息。

## 约定

- ID 是带前缀的字符串（`prof_`、`sess_`、`evt_`、`rec_`、`cfg_` 等）。
- 凡是属于玩家的概念，每个业务行都带有 `profile_id`。
- 档案使用软删除（`deleted_at`）；硬删除只保留给从不引用用户文件的行。
- 除仅追加表（`game_event`、`review_record`）外，`created_at`/`updated_at` 均来自
  `TimestampMixin`。
- JSON 列使用 SQLite 的 JSON 类型。不要在其中存储密钥。

## 表

### `user_profile`

`id`、`display_name`（≤80）、`avatar_path`、`is_active`、`settings_json`、
`deleted_at`、时间戳字段。同一时间恰好有一个活动档案（由服务层强制）。删除档案会重新
分配活动标记，并让该档案从列表端点中隐藏，但不会触碰它的对局。

### `device`

`id`、`profile_id`、`device_name`、`hostname`、`agent_version`、`last_seen_at`、
`status`。每个档案会预先写入一台本地设备。为将来的多设备采集预留。

### `game_session`

`id`、`profile_id`、`device_id`、`game_mode`、`started_at`、`ended_at`、
`result_rank`、`hero_id`、`hero_name`、`game_build`、`recording_status`、
`analysis_status`、`highlight_score`、`summary_json`、`log_path`、
`log_start_offset`、`source`、`confidence`、`stop_reason`、`error_message`、
时间戳字段。

索引：`(profile_id, started_at)`、`(profile_id, ended_at)`。
`source` 取值为 `LOG`、`PROCESS_FALLBACK` 或 `MANUAL`；`confidence` 反映解析器的
确定程度（正常 `LOG` 开局为 0.9，进程回退为 0.5），是识别质量的参考，不代表
胜率、排名或分析得分。`result_rank` 是从对局结果解析出的最终名次，未识别时为空。

### `game_event`

`id`、`session_id`、`event_type`、`event_time`、`video_time_ms`、
`recording_time_ms`、`source`、`confidence`、`payload_json`、`parser_version`、
`evidence_level`、`verification_status`、`raw_reference`、`raw_line`、`source_line_no`、
`is_key`、`dedupe_key`、`run_id`、`created_at`。
`raw_line` 仅在启用 `privacy_keep_raw_lines` 时填充。
`recording_time_ms` 是事件在录像内的位置，会被限制在 `[0, recording.duration_ms]`
区间。`(session_id, dedupe_key)` 唯一，因此重新运行不会重复产生事件。事件仅追加；
时间线先按 `event_time`、再按 id 排序。

### `recording`

`id`、`profile_id`、`session_id`（唯一）、`source_path`、`output_path`、
`duration_ms`、`file_size`、`codec`、`resolution`、`fps`、`status`、`checksum`、
`source`、`started_at`、`ended_at`、`error_message`、时间戳字段。

每个对局一个录像。`status` 依次为 `PENDING → STARTING → RECORDING →
STOPPING → COMPLETED`，其中 `FAILED`、`INTERRUPTED` 和 `UNAVAILABLE` 为终态。
源路径会保留；生成的资源存放在其他位置。

### `log_source_state`

`id`、`path`（唯一）、`profile_id`、`offset_bytes`、`file_size`、`file_identity`、
`updated_at`。按每个 Power.log 记录最后读取的字节，使重启后可以增量续读，而不是
重放整局游戏。

### `analysis_run`

`id`（`run_`）、`profile_id`、`session_id`、`status`、`trigger_kind`、
`parser_version`、`idempotency_key`（唯一）、`retry_count`、`started_at`、
`completed_at`、`stats_json`、`error_code`、`error_message`、时间戳字段。
每次分析尝试一行；`trigger_kind` 为 `MANUAL` 或 `AUTO_FIRST_PLACE`。已完成的
运行会被复用，除非调用方强制新建。

### `highlight`、`video_task`、`video_asset`、`review_record`

阶段 3 会把候选区间写入 `highlight`（`profile_id`、`start_ms`、`end_ms`、`score`、
`highlight_type`、`title`、`reason`、`status`、`event_ids_json`、`confidence`、
`metadata_json`、`edited_at`）。候选状态为 `PROPOSED`；编辑者可以设置为 `EDITED`、
`ACCEPTED` 或 `REJECTED`。

阶段 4 使用 `video_task` 持久化渲染任务：`task_type`（`FULL_MATCH`/`SHORT`/`COVER`）、
`orientation`、`template_id`、`template_version`、`idempotency_key`（唯一）、
`highlight_id`、`timeline_json`、`params_json`、`output_path`、`progress`、
`progress_message`、`retry_count`、`cancel_requested` 与错误字段。完整对局的
`timeline_json` 是版本 `2.0` 的分段计划（OPENING/BODY/INTERACTION/OUTRO；启用变速时
BODY 拆成多段并带 `source_start_ms/source_end_ms/speed/segment_type`），并内嵌
`speed_plan` 快照；`params_json` 记录所选规划 hash、策略、目标时长与预计成片时长。
启用时间段拼接的完整对局任务使用 `TIME_SPLICE` 策略，`timeline_json` 保存
`TIME_SPLICE_KEEP` / `TIME_SPLICE_GAP` 分段，`params_json.time_splice` 保存渲染请求
的选段、逐间隙处理策略（`REMOVE` 或各自倍速的 `FAST_FORWARD`）与生成的规划；
原始录像不受影响。
`video_asset` 保存成片文件路径、时长、分辨率、大小、
封面、画面方向、`template_id`、`quality_status` 与 `quality_report_json`。
`review_record` 仍留待发布审批阶段。

### `video_template`

`id`（`vtpl_`）、`profile_id`、`template_id`、`name`、`version`、`config_json`、
时间戳字段；`(profile_id, template_id)` 唯一。内置模板来自
`services/local-api/templates/*.json`，该表只保存通过 schema 校验的档案级覆盖
配置。每条记录都属于一个档案。`config_json.speed` 保存变速策略（目标时长、策略、
各段默认倍速、保护缓冲、空闲阈值与高倍速音频处理）。
`config_json.time_splice` 保存手动时间段拼接的启用开关、最大段数、默认间隙处理
方式与快进倍速；它和自动变速策略互斥。该配置随模板 JSON 保存，不新增表或列。

### `video_playback_plan`

`id`（`vplan_`）、`profile_id`、`session_id`、`template_id`、`template_version`、
`config_hash`、`strategy`、`target_duration_ms`、`source_duration_ms`、
`output_duration_ms`、`reachable`、`segments_json`、`warnings_json`、`edited_at`
与时间戳；`(session_id, template_id)` 唯一。保存“某对局 + 某模板”的变速规划，
人工改速与锁定只改这张表，不回写模板；`config_hash` 用于判断规划是否因模板变更而
过期。

### `publish_account`、`publish_task`

凭据引用与发布尝试。`credential_ref` 指向一个 DPAPI 密钥；数据库中不存储任何 token。
在发布适配器实现并通过审批之前，这些表刻意保持未使用。

### `system_config`

`id`、`scope`、`config_key`、`value_json`、`encrypted_value`、时间戳字段。在
`(scope, config_key)` 上唯一。运行时设置使用 `global` 作用域和点分键，例如
`capture.log_dir`。OBS 密码绝不写入此处。

## 迁移

`services/local-api/migrations/versions/8109e6c872c1_initial_schema.py` 创建所有表。
当 `BGS_AUTO_MIGRATE=true`（开发环境默认）时，API 在启动时执行 `alembic upgrade head`。
手动命令：

```powershell
cd services\local-api
..\..\.venv\Scripts\python -m alembic upgrade head
..\..\.venv\Scripts\python -m alembic revision --autogenerate -m "change"
```

## 备份与重置

数据库和原始录像是用户数据。备份时请停止应用并复制 `data\`（或已配置的数据根目录）。
要重置开发环境，删除 `data\battlegrounds.db` 和 `data\recordings` 文件夹；绝不要自动
删除用户的数据根目录。


## 对局删除

`game_session.deleted_at` 是软删除标记。从 UI 删除一场对局会设置该时间戳，并把这个
对局（及其录像、事件和片段）从所有按档案划分的列表与统计中排除。应用绝不会删除原始
视频文件。
