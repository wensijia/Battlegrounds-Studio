> **中文** · [English](05-game-log-analysis.en.md)

# 05 — 游戏日志分析

Battlegrounds Studio **被动**读取炉石传说的 `Power.log`。它绝不注入代码、附加调试器、
挂钩进程或读取游戏内存。该日志是游戏为自身诊断而写入的文件；采集代理只以读取方式打开
它，并记住一个字节偏移量。

## 日志位置

现代版本的炉石传说每次启动都会写入一个文件夹：

```text
F:\Battle.net\Hearthstone\Logs\Hearthstone_2026_12_10_11_17_33\Power.log
```

Battlegrounds Studio 既接受直接包含 `Power.log` 的文件夹，也接受上级 `Logs` 文件夹；
对于后者，它会选择 `Power.log` 最新的子文件夹。

## 启用 Power.log

只有当诊断配置启用时，炉石传说才会写入 `Power.log`。游戏更新或 Battle.net 修复可能
移除该配置，导致文件夹里只剩下 `Hearthstone.log` 以及其他低细节日志。

创建 `<Hearthstone install>\log.config`（位于 `Hearthstone.exe` 旁边，而不是
`Logs\` 内部），内容为：

```ini
[Power]
LogLevel=1
FilePrinting=true
ConsolePrinting=false
ScreenPrinting=false
Verbose=true
```

然后完全退出并重新启动炉石传说。游戏进入主菜单后，会出现新的
`Logs\Hearthstone_<timestamp>\Power.log`。如果该文件仍然不存在，请确认游戏没有写入
其他安装目录，并使用 设置 → 日志目录 → **使用路径** 指向实际文件夹。

## 发现

发现顺序（`app/agent/log_discovery.py`）：

1. 设置中的手动覆盖（`capture_log_dir`）——置信度 1.00。
2. `BGS_AGENT__LOG_DIR` 环境变量——0.95。
3. 运行中的 `Hearthstone.exe` 路径（`<exe_dir>\Logs`）——0.99，以及
   `<exe_dir>\Hearthstone\Logs`——0.90。正是这一点让 Battle.net 托管的安装也能
   工作，即使 Windows 注册表中没有 Blizzard 键。
4. 已知的 Blizzard/Steam/Program Files 位置以及注册表 `InstallLocation`。
5. 对本地磁盘根目录做浅层扫描，查找常见的 Battle.net/炉石传说目录结构——0.55。

候选路径会按不区分大小写去重，并依次按 `has_power_log`、`exists`、置信度排序。
含 `Power.log` 的文件夹优先于不含的文件夹。

每次启动游戏都会创建新的带时间戳文件夹。当采集代理看到游戏进程在消失后重新出现时，
会使缓存失效（`rescan()`），从而选择新文件夹，而不是上一局游戏的文件。

启动文件夹本身在 `Power.log` 之前就已创建；因此即使日志尚不存在，采集代理也会选择并
监视最新的带时间戳文件夹，并在游戏开始写入后的一个轮询周期（0.5 秒）内完成接入。
如果应用在进行中的游戏期间重启，尾部读取器会从已存储的偏移量回退到当前游戏的
`CREATE_GAME` 行，而不是静默地从 EOF 开始；已结束的游戏（最后一个 `CREATE_GAME`
之后出现终止性的 `PLAYSTATE`/`STATE` 标记）仍会被跳过。重放定位只认 GameState 流中的
`CREATE_GAME`；`PowerTaskList` 流中的重复行不会被当作对局起点。

## 增量读取

`PowerLogTailer`：

- 从持久化的偏移量开始；若不存在偏移量，则从 EOF 开始（因此首次运行不会重放旧对局）；
- 每次轮询最多读取 8 MB，文件轮询间隔为 0.5 秒；
- 缓冲末尾不完整的行，只解析完整的行；
- 检测截断（`size < offset`）与轮转，重置为 0，并报告 `rotated=True`；
- 以替换字符容忍 UTF-8 解码错误，而不是崩溃；
- 把文件缺失当作普通状态报告，而不是异常。

每批读取后，偏移量会持久化到 `log_source_state`，因此重启后会从停止处继续。

## 解析器契约

`PowerLogParser.version = "power-log/1.4"`。每个 `ParsedEvent` 携带事件类型、载荷、
置信度、原始行、证据等级（`DIRECT`/`OBSERVED`/`INFERRED`/`UNKNOWN`）和验证状态。只解释稳定的标记：

| 触发条件 | 事件 | 置信度 |
| --- | --- | --- |
| `CREATE_GAME` | `GAME_STARTED` | 0.90 |
| `TAG_CHANGE Entity=GameEntity tag=TURN` | `TURN_CHANGED` | 0.70 |
| `tag=STEP` | `GAME_PHASE_CHANGED` | 0.60 |
| 本地英雄 `PLAYSTATE` = `WON`/`LOST`/`TIED` | `GAME_ENDED` | 0.85 |
| `tag=STATE value=COMPLETE` | `GAME_ENDED`（按排名推导胜负） | 0.80 |
| `BACON_IN_COMBAT_PHASE=1`（优先）或 `BLOCK_START ATTACK`/`DEATHRATTLE` | `COMBAT_STARTED` | 0.90 / 0.50 |
| `BACON_IN_COMBAT_PHASE=0` 或战斗阶段结束 | `COMBAT_ENDED` | 0.90 / 0.50 |
| 战斗结束后下一次 `MAIN_ACTION` | `COMBAT_DAMAGE_SUMMARY`（生命/护甲变化，结果未知） | 0.70 / 0.40 |
| `BLOCK_START ... cardId=TB_BaconShop_DragBuy`，目标为 `HAND` | `MINION_PURCHASED` | 0.80 |
| `BLOCK_START ... cardId=TB_BaconShop_DragSell`，目标为 `SETASIDE` | `MINION_SOLD` | 0.80 |
| `cardId=TB_BaconShop_8p_Reroll_Button` | `SHOP_REROLLED` | 0.75 |
| `TAG_CHANGE` 本地英雄 `tag=DAMAGE` | `HERO_DAMAGED` | 0.80 |
| `TAG_CHANGE` 本地英雄 `tag=PLAYER_TRIPLES` 增加 | `TRIPLE_CREATED` | 0.80 |
| `PLAYER_LEADERBOARD_PLACE` 确认为本地玩家 | `PLAYER_RESULT` | 0.80 |
| 本地玩家 `BATTLEGROUND_QUEST_REWARD` + `DISCOVER=1` 候选 | `REWARD_CANDIDATES_SHOWN`（不确认选择） | 0.60 |
| `PLAYSTATE=WON` 且无排名信息 | `PLAYER_RESULT` 排名 1 | 0.85 |
| `FULL_ENTITY` + `HERO_ENTITY`（真实的酒馆战棋英雄） | `HERO_IDENTIFIED` | 0.70 |
| `Player ... CardID=*HERO*`（合成回退） | `HERO_IDENTIFIED` | 0.60 |

规则：

- 包含 `PowerTaskList.DebugPrintPower()` 的行会被忽略，因为日志会在该任务列表流中
  重复每一行 GameState。
- 本地席位通过 `Player ... GameAccountId=[hi=… lo=…]` 识别（机器人账户为 `hi=0 lo=0`）；
  只有本地玩家的英雄、购买和受伤会被记录，不再假设 `PlayerID=1`。
- 对局进行中再次出现 `CREATE_GAME` 视为重连：不会新建对局，快照期间的事件会带
  `snapshot=true`、置信度不高于 0.4，并在下一个 `BLOCK_START` 恢复；这些事件不会进入
  高光评分。
- `TB_BaconShop_DragBuy_Spell` 不计为普通购买；它是英雄技能/法术变体，可以指定其他
  玩家的随从为目标。
- `TB_BaconShop_HERO_PH` 占位英雄会被忽略。
- `CREATE_GAME` 之前的行会被忽略。
- `GAME_ENDED` 之后，后续行会被忽略，直到出现新的 `CREATE_GAME`。
- 重复的回合/阶段会被抑制；`GAME_ENDED` 最多发出一次。
- 只信任本地英雄/玩家实体上的终止性 `PLAYSTATE` 值（`WON`、`LOST`、`TIED`）；对手和
  随从的 `PLAYSTATE` 不会决定对局结果。
- 三连以本地英雄的 `PLAYER_TRIPLES` 计数增加为准；已在 12 月 11 日的 17 局真实日志中
  验证，16 局共识别 41 次三连。
- 奖励只统计“候选出现”：要求 `CARDTYPE=BATTLEGROUND_QUEST_REWARD`、`DISCOVER=1` 且
  控制者为本地玩家；事件携带 `selection_confirmed=false`。候选消失或阵容变化不能推断选择。
- 战斗伤害统计在 `BACON_IN_COMBAT_PHASE` 边界内采样本地英雄的 `DAMAGE`/`ARMOR`；
  生命值 = `-DAMAGE` 变化。`combat_result` 固定 `UNKNOWN`，`result_confirmed=false`；
  采样不完整时字段为空并标记 `damage_data_complete=false`。
- 奖励和战斗伤害统计属于 `OBSERVED`/`PARTIAL` 证据；置信度只表示识别把握，不表示
  业务结论已被确认。
- 如果日志只给出 `STATE=COMPLETE`，则用最终排名推导结果：第 1 名为 `WON`，其余为
  `LOST`；酒馆战棋没有平局。
- 不会臆造英雄、排名或 MMR。如果日志未识别出英雄，UI 会显示 "Not identified"（未识别）。

时间戳从日志前缀（`D 11:17:33.123`）按本地时间解析，并转换为 UTC。如果得到的时间比
当前时间超前两小时以上（跨午夜回绕），则减去一天。

## 对局映射

- `GAME_STARTED` 以 `source=LOG`、`confidence=0.9` 打开一个 `game_session`，并创建
  待启动的 `recording`；日志模式下 OBS 延迟到首个非快照 `MINION_PURCHASED` 才启动。
  若该事件始终未出现，对局会正常关闭并标记录像未启动。
- `GAME_ENDED` 在 `GAME_ENDED` 后继续录像，监听 `LoadingScreen.log` 中 `GAMEPLAY → BACON` 的场景
  卸载标记；玩家离开对局棋盘后 1 秒停止。若该日志不可用，则以
  `capture_post_game_max_wait_seconds`（默认 60 秒）为兜底上限。
- 如果没有收到 `GAME_ENDED`，进程退出会在 30 秒宽限期后结束日志对局；`stop_reason`
  记录原因。
- 如果没有可用的 `Power.log` 源且 `capture_fallback_record` 为 true，则在首次看到
  进程后 `capture_fallback_seconds` 启动一个 `PROCESS_FALLBACK` 对局。其置信度为
  0.5，UI 会把它标注为回退。

## 隐私

`privacy_keep_raw_lines` 控制是否把原始日志行存入 `game_event.raw_line`。原始行可能
包含玩家名称；在共用电脑上请保持该设置关闭。绝不要发布原始日志。

## 已知限制

- 解析器理解生命周期标记、酒馆购买/出售/刷新、三连、本地英雄受伤、战斗起止和战斗
  伤害统计，但不会重建完整棋盘状态、随从属性、**每一场战斗的胜负**、奖励选择或 MMR。
- 奖励：可以识别候选出现，但日志没有可靠的“本地玩家最终选择了哪一项”标记；因此
  不生成选择事件，UI 显示“最终选择：未知”。
- 战斗：不生成 `COMBAT_WON`/`COMBAT_LOST`/`COMBAT_TIED`。伤害和护甲变化只作为局势
  统计，不能证明单场战斗胜负。
- 日志没有可靠的“英雄选择已锁定”标记；录制起点使用首个实时、非快照的
  `MINION_PURCHASED` 作为最佳努力边界，迟到接入重放中的历史购买不会触发录制。
- 炉石传说日志格式不是稳定的公共 API；匹配模式可能在不同版本间变化。版本字符串的
  存在是为了让未来的解析器可以共存。
- 在长时间对局中，`Power.log` 可能很大（数十 MB）。尾部读取器是增量的，但完整重放
  被有意限制为每次轮询 8 MB。
