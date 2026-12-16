> **中文** · [English](09-test-plan.en.md)

# 09 — 测试计划

## 自动化检查

在仓库根目录运行：

```powershell
# backend
.\.venv\Scripts\python -m pytest services\local-api\tests -q
.\.venv\Scripts\python -m ruff check services\local-api\app services\local-api\tests
.\.venv\Scripts\python -m mypy services\local-api\app

# frontend
pnpm --dir apps\desktop typecheck
pnpm --dir apps\desktop lint
pnpm --dir apps\desktop test
pnpm --dir apps\desktop build
```

最近一次本地结果：**159 个后端测试通过**、**26 个前端测试通过**，ruff 无告警，
mypy 无告警（86 个源文件），vue-tsc 无告警，ESLint 无告警，生产构建成功。

## 后端覆盖

| 文件 | 验证内容 |
| --- | --- |
| `tests/test_api.py` | 健康检查 + 请求 ID、错误封装、预置档案、档案 CRUD/重复/空名、通过 `X-Total-Count` 验证按档案隔离对局、配置 PATCH、非法日志目录被拒、仪表盘警告、目录列表 |
| `tests/test_parser.py` | 完整事件生命周期、每个事件都带日志时间戳、对局前的日志行被忽略、重复 `GAME_ENDED` 被抑制、对局之间的解析器重置、按 `GameAccountId` 识别本地席位、本地英雄三连、只由本地英雄决定终局结果、重连快照标记 |
| `tests/test_tailer.py` | 追加 + 半行缓冲、文件缺失、截断/轮转、按最大字节分块 |
| `tests/test_models.py` | 不带显式 `created_at` 插入 `game_event`（回归测试） |
| `tests/test_obs_recorder.py` | OBS 收尾竞态：ffprobe 轮询会等到文件稳定且可播放后，才将录像标记为完成；探测失败时保留原因、文件存在但无法校验时保持 `PENDING_VERIFICATION`、OBS 未返回路径时报错；`StartRecord` 失败时重建连接并重试、耗尽后抛错 |
| `tests/test_tooling.py` | ffmpeg/ffprobe 解析顺序：环境变量覆盖、PATH、常见安装位置回退、缺失返回 `None`，以及缺失结果的短时负缓存 |
| `tests/test_runner_verification.py` | 录制后台校验：`PENDING_VERIFICATION` 与旧版误判记录自愈、元数据补全、重试耗尽后才标记 `FAILED`、无路径记录跳过；首名对局校验后补触发自动分析、非首名不触发；`/agent/status` 的 `tools` 块 |
| `tests/test_analysis_queue.py` | 自动分析队列：同一对局去重、只分析符合条件的第一名对局、启动重扫只补未分析的第一名 |
| `tests/test_log_discovery.py` | `Power.log` 尚不存在时也会监视带时间戳的启动目录；包含该日志的目录优先；直接布局不会被误认为对局目录 |
| `tests/test_runner_offsets.py` | 进行中对局回退：后续没有终止标记时使用 `CREATE_GAME`；已结束的对局不会重放 |
| `tests/test_scoring.py` | 可解释的片段评分、合并、录像边界、空时间线、重连快照不参与评分 |
| `tests/test_analysis_api.py` | 分析 → 时间线/高光片段、片段 PATCH、幂等运行、强制重新分析 |
| `tests/test_video.py` | 完整对局/竖屏短片渲染、QC、幂等、失败重试、原始录像哈希不变、ASS、10 个测试源验收 |
| `tests/test_full_replay.py` | 输出分辨率不放大、模板档案级覆盖与校验、开场/互动/片尾时长与音轨图、禁用片尾后不生成分段与素材、禁用封面后不生成封面文件且 `cover_path` 为空、封面配置经模板 API 持久化、渲染请求传入单条/多条 BGM、图片片尾渲染、视频片尾、-14 LUFS/-1 dBTP、结束渐隐、独立音轨静音、全部音轨关闭的静音成片、模板 API、自定义模板创建/删除与内置回退、自定义模板渲染完整对局 |
| `tests/test_cover.py` | 封面模板覆盖标题/副标题与自定义背景色、颜色字段校验、旧模板缺少 `cover` 字段时默认启用 |
| `tests/test_speed_plan.py` | 战斗配对与终局标记、事件保护窗口与证据等级、空闲/思考阈值、分段覆盖无空洞、目标时长可达/不可达、整体变速单段规划与模式互斥、人工改速与锁定、源/成片时间映射 |
| `tests/test_playback_plan_api.py` | 规划生成/读取、人工改速保存与越界拒绝、整体变速 API 摘要与规划、模板变更后 `stale`、任务使用已保存规划、规划内容/模板配置/BGM 路径改变幂等键并创建新任务 |
| `tests/test_time_splice.py` | 时间段拼接与自动变速互斥、每个间隙独立倍速快进或减除、间隙边界与顺序对齐校验、未选段间隙默认策略、保留段数限制、混合策略真实 FFmpeg 成片渲染 |
| `tests/test_runner_offsets.py` | 日志对局等待首个实时随从购买才启动录制、快照购买不触发、回退模式立即录制、迟到接入；`GAME_ENDED` 后按可配置短延迟停录且无需等待场景退出 |
| `tests/test_auto_analysis.py` | 获得第一名的已完成对局会自动触发 `AUTO_FIRST_PLACE` 分析 |
| `tests/test_api.py`（删除/日志） | 软删除的对局会从列表中消失，按 ID 访问返回 404；`/logs` 解析 JSON 条目并按级别/关键字过滤 |
| `tests/test_video_assets.py` | 删除成片默认保留文件、`delete_files=true` 删除成片与封面、数据根之外的文件不删除并记入 `file_errors`、记录不存在返回 404 |
| `tests/test_file_browser.py` | 浏览默认目录、文件路径列出父目录、按后缀过滤、相对路径/数据根之外路径被拒绝；驱动器列表格式化排序与 `/system/drives` 响应结构 |

### 变速剪辑人工验收

使用三段 ≥25 分钟的真实对局（普通招募/战斗交替、存在长等待、多个关键操作与终局、多首 BGM），
在分析页生成规划并渲染完整对局，核对：普通招募按策略加速、关键操作与战斗保持 1x、
终局完整保留、目标时长参与规划、不可达时给出原因、音画同步、BGM 不随倍速变化、
源/成片时间映射一致、改速或锁定后重新渲染生效。另需切换模板到整体变速，确认整局主体
只按一个倍速播放且内容完整、开片尾时长不变、游戏原声按倍速处理、BGM 仍独立。
验收记录附在发布说明中。

测试使用临时数据根目录、被禁用的采集代理和模拟 OBS。它们绝不会接触开发者
的真实数据库。

## 前端覆盖

`tests/format.test.ts` 覆盖字节/时长/日期格式化、相对时间和标题大小写。
`tests/timeline.test.ts` 覆盖变速分段输出时长、开场偏移与预计成片计算。
`tests/pickerHistory.test.ts` 覆盖文件选择器路径历史的去重、数量上限、移除/清空、损坏数据忽略与上次目录记忆。
`tests/timeSplice.test.ts` 覆盖保留时间段的排序、合并与克隆、间隙推导与标识、每个间隙的时长估算、策略继承与批量同步、空/越界/段数/倍速/间隙对齐校验。`tests/timeSpliceDialog.test.ts` 覆盖逐间隙切换策略与倍速、勾选多个间隙后统一应用，以及确认时提交逐间隙 `gaps` 请求。`tests/sessionsView.test.ts` 覆盖最终排名与置信度说明、批量删除、文件删除选项与部分失败提示，以及收到 `session.ended` 后自动刷新对局列表。
与区域设置相关的断言经过编写，可在英文和中文 Windows 上同时通过。

UI 语言检查为手动进行：应用必须以中文启动，可从顶栏切换到英文，刷新后保持
所选语言，并且绝不显示未翻译的消息键。

## 手动端到端检查清单

1. `.\scripts\check-env.ps1` —— 必需工具正常。
2. `.\scripts\dev-start.ps1 -MockObs` 进行模拟运行，或在 OBS 运行时执行
   `.\scripts\dev-start.ps1` 进行真实采集 —— UI 会在
   `http://127.0.0.1:1420` 打开。
3. 仪表盘显示预置档案、OBS 为 `CONNECTED`（真实或 `MOCK`），并在缺少
   `Power.log` 时显示警告。
4. 在炉石传说运行时，等待 `GAME DETECTED`；开始/加入一局游戏。
5. 在 UI 中，对局页面会在录像期间显示一个置信度 90% 的 `LOG` 对局。
6. 结束游戏并出现结算动画，**不要点击结束结算**：约 3 秒后自动停录，对局结束、
   录像记录变为 `COMPLETED`、历史列表自动刷新；详情页可播放该 MP4 并显示
   事件时间线。可在模板/配置中调整 `capture_post_game_delay_seconds` 验证延迟生效。
7. 打开录像页：卡片可内联播放；“打开对局”会链接回去。
8. 切换档案：前一档案的对局/录像消失；创建、重命名并删除一个档案。
9. 在录像中途重启 API；重启后对局为 `INTERRUPTED`，原因为
   `AGENT_RESTART`，绝不会卡在 `RECORDING`。
10. `.\scripts\dev-stop.ps1` —— 端口 8787/1420 被释放。
11. 在对局页面确认已识别名次的对局显示「最终排名」，没有名次的对局显示
    「未识别」，并能看到置信度说明（识别质量参考，不代表胜率或分析得分）。
12. 勾选多个对局并批量删除：已选记录从历史中消失，未选记录保留；不勾选
    「同时删除本地录像文件」时文件仍在磁盘上，勾选后已选对局的录像文件被移除。
13. 在模板管理启用「时间段拼接」并保存，确认自动变速选项被取消勾选；对该模板触发
    完整对局生成，应先在选段对话框的对局时间条上标记多个保留段。确认只列出这些
    保留段之间的全部间隙；逐项设置不同的「倍速快进」/「直接减除」和快进倍速，
    再勾选多个间隙测试批量应用。渲染后检查保留段按原速出现、每个快进间隙按各自
    倍速缩短且原声保音高、减除间隙不进入成片，原始录像保持不变。
14. 重新进入模板管理关闭时间段拼接，确认可继续使用原有分段/整体变速；再对
    高光短片确认不会出现选段对话框。

当前开发机已使用真实的炉石传说 `Power.log`、真实的 OBS Studio 5.7.6 以及
一局合成对局跑通了步骤 1–7，完成了从开始→录像→停止的完整循环
（2560x1440 60 fps H.264，在 OBS 完成封装后探测）。20 局真实对局的采集活动
仍待开展。

## 真实对局验收活动（20 局）

预检，每台机器执行一次：

1. OBS 正在运行并已启用 WebSocket；在设置中保存其密码。
2. `log.config` 已启用 `Power.log`（见 docs/05），且写入后已重启炉石传说。
3. 运行 `.\scripts\dev-start.ps1`（不加 `-MockObs`）并打开
   <http://127.0.0.1:1420>。
4. 仪表盘显示检测到游戏进程、OBS 已连接、`Power.log` 正常。

对 20 局中的每一局，用表格记录对局 ID、开始/结束时间、录像状态、时长、
文件大小和任何异常：

| # | 对局 | 录像 | 时长 | 可播放 | 事件 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | | | | | | |

一局通过的标准是：

- 恰好创建一个 `LOG` 对局（无重复，无回退对局）；
- OBS 录像在开局后几秒内开始；
- 对局在游戏结果之后结束，停止原因为 `GAME_ENDED`；
- 录像为 `COMPLETED`，可探测出时长，并能从头到尾播放；
- 事件时间线有序，且至少包含开始、回合、英雄和结束；
- API 重启后录像文件仍保持关联。

调查任何 `FAILED`/`INTERRUPTED` 录像，并将其日志摘录保留在
`data/logs/app.log` 中。

## 带截图的冒烟测试

```powershell
.\.venv\Scripts\python scripts\ui-smoke.py
```

需要 API 运行在 8787 端口，并需要 Microsoft Edge（Playwright 通道 `msedge`）。
它会访问每个路由，页面出错即失败，并把截图写入 `data/screenshots/`。

## 已知缺口

- 已验证一次简短的真实 OBS 采集；跨 20 局真实对局的持续采集、场景校验和
  磁盘吞吐仍待验证。
- 未安装 Rust/cargo，因此 Tauri 包未在此机器上编译；脚手架、图标和配置均已
  就位。
- 炉石传说各版本之间的日志格式变化不会被自动检测；解析器测试夹具为合成
  数据，基于稳定标记。
- 没有负载/性能测试；采集代理一次只处理一局本地对局。
- 发布、渲染、LLM 和 TTS 路径没有测试，因为它们尚未实现。

## 变更的完成定义

- 为新行为添加或更新单元测试。
- 后端：ruff + mypy + pytest 通过。
- 前端：typecheck + lint + vitest + build 通过。
- 行为或契约变化时更新文档和 CHANGELOG。
- 不新增明文密钥，不新增对游戏进程的交互。
