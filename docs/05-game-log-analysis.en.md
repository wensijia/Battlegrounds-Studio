> [中文](05-game-log-analysis.md) · **English**

# 05 — Game Log Analysis

Battlegrounds Studio reads Hearthstone's `Power.log` **passively**. It never
injects code, attaches a debugger, hooks the process, or reads game memory. The
log is a file the game writes for its own diagnostics; the agent only opens it for
reading and remembers a byte offset.

## Log location

Modern Hearthstone writes one folder per launch:

```text
F:\Battle.net\Hearthstone\Logs\Hearthstone_2026_12_10_11_17_33\Power.log
```

Battlegrounds Studio accepts either a folder containing `Power.log` directly or a
parent `Logs` folder; in the latter case it selects the child folder with the
newest `Power.log`.

## Enabling Power.log

Hearthstone only writes `Power.log` when its diagnostic config enables it. A game
update or Battle.net repair can remove that config, which leaves the folder with
only `Hearthstone.log` and other low-detail logs.

Create `<Hearthstone install>\log.config` (next to `Hearthstone.exe`, not inside
`Logs\`) with:

```ini
[Power]
LogLevel=1
FilePrinting=true
ConsolePrinting=false
ScreenPrinting=false
Verbose=true
```

Then fully exit and relaunch Hearthstone. A new
`Logs\Hearthstone_<timestamp>\Power.log` appears once the game reaches the main
menu. If the file is still absent, confirm the game is not writing to a different
install and use Settings → log directory → **Use path** to point at the actual
folder.

## Discovery

Discovery order (`app/agent/log_discovery.py`):

1. Manual override from settings (`capture_log_dir`) — confidence 1.00.
2. `BGS_AGENT__LOG_DIR` environment variable — 0.95.
3. The running `Hearthstone.exe` path (`<exe_dir>\Logs`) — 0.99, plus
   `<exe_dir>\Hearthstone\Logs` — 0.90. This is what makes Battle.net-managed
   installs work even when the Windows registry has no Blizzard key.
4. Known Blizzard/Steam/Program Files locations and registry `InstallLocation`.
5. A shallow scan of local drive roots for common Battle.net/Hearthstone layouts
   — 0.55.

Candidates are deduplicated case-insensitively and ranked by
`has_power_log`, `exists`, then confidence. A folder with a `Power.log` wins over
a folder without one.

Each game launch creates a new timestamped folder. When the agent sees the game
process appear after being absent, it invalidates the cache (`rescan()`) so the
new folder is selected instead of the previous game's file.

The launch folder itself is created before `Power.log`; the agent therefore
selects and watches the newest timestamped folder even while the log is still
absent, and attaches within one poll (0.5 s) when the game starts writing.
If the app is restarted during a live game, the tailer rewinds from its stored
offset to the current game's `CREATE_GAME` line instead of silently starting at
EOF; a finished game (terminal `PLAYSTATE`/`STATE` marker after the last
`CREATE_GAME`) is still skipped. Replay anchoring only accepts `CREATE_GAME`
from the GameState stream; the duplicate line in the `PowerTaskList` stream is
never used as a game start.

## Incremental reading

`PowerLogTailer`:

- starts at the persisted offset, or at EOF when no offset exists (so the first
  run does not replay an old game);
- reads at most 8 MB per poll with a 0.5 s file poll interval;
- buffers a trailing partial line and only parses complete lines;
- detects truncation (`size < offset`) and rotation, resets to 0, reports
  `rotated=True`;
- tolerates UTF-8 decoding errors with replacement instead of crashing;
- reports a missing file as a normal status, not an exception.

The offset is persisted to `log_source_state` after each batch, so a restart
continues where it stopped.

## Parser contract

`PowerLogParser.version = "power-log/1.4"`. Each `ParsedEvent` carries an event
type, a payload, a confidence, the raw line, an evidence level
(`DIRECT`/`OBSERVED`/`INFERRED`/`UNKNOWN`), and a verification status. Only
stable markers are interpreted:

| Trigger | Event | Confidence |
| --- | --- | --- |
| `CREATE_GAME` | `GAME_STARTED` | 0.90 |
| `TAG_CHANGE Entity=GameEntity tag=TURN` | `TURN_CHANGED` | 0.70 |
| `tag=STEP` | `GAME_PHASE_CHANGED` | 0.60 |
| local hero `PLAYSTATE` = `WON`/`LOST`/`TIED` | `GAME_ENDED` | 0.85 |
| `tag=STATE value=COMPLETE` | `GAME_ENDED` (result from placement) | 0.80 |
| `BACON_IN_COMBAT_PHASE=1` (preferred) or `BLOCK_START ATTACK`/`DEATHRATTLE` | `COMBAT_STARTED` | 0.90 / 0.50 |
| `BACON_IN_COMBAT_PHASE=0` or combat phase ends | `COMBAT_ENDED` | 0.90 / 0.50 |
| next `MAIN_ACTION` after combat | `COMBAT_DAMAGE_SUMMARY` (health/armor deltas, result unknown) | 0.70 / 0.40 |
| `BLOCK_START ... cardId=TB_BaconShop_DragBuy` + target to `HAND` | `MINION_PURCHASED` | 0.80 |
| `BLOCK_START ... cardId=TB_BaconShop_DragSell` + target to `SETASIDE` | `MINION_SOLD` | 0.80 |
| `cardId=TB_BaconShop_8p_Reroll_Button` | `SHOP_REROLLED` | 0.75 |
| `TAG_CHANGE` local hero `tag=DAMAGE` | `HERO_DAMAGED` | 0.80 |
| local hero `tag=PLAYER_TRIPLES` increases | `TRIPLE_CREATED` | 0.80 |
| `PLAYER_LEADERBOARD_PLACE` confirmed for local player | `PLAYER_RESULT` | 0.80 |
| local `BATTLEGROUND_QUEST_REWARD` + `DISCOVER=1` candidates | `REWARD_CANDIDATES_SHOWN` (no selection) | 0.60 |
| `PLAYSTATE=WON` with no placement | `PLAYER_RESULT` rank 1 | 0.85 |
| `FULL_ENTITY` + `HERO_ENTITY` (real BG hero) | `HERO_IDENTIFIED` | 0.70 |
| `Player ... CardID=*HERO*` (synthetic fallback) | `HERO_IDENTIFIED` | 0.60 |

Rules:

- Lines containing `PowerTaskList.DebugPrintPower()` are ignored because the log
  repeats each GameState line in that task-list stream.
- The local seat is identified from `Player ... GameAccountId=[hi=… lo=…]`
  (bot accounts use `hi=0 lo=0`). Only the local player's hero, purchases, and
  damage are recorded; `PlayerID=1` is no longer assumed.
- A second `CREATE_GAME` while a game is active is a reconnect: it does not open
  a new session. Events during the snapshot carry `snapshot=true` and confidence
  at most 0.4 until the next `BLOCK_START`; they are excluded from highlight
  scoring.
- `TB_BaconShop_DragBuy_Spell` is not counted as a normal purchase; it is a
  hero-power/spell variant that can target other players' minions.
- `TB_BaconShop_HERO_PH` placeholder heroes are ignored.
- Lines before `CREATE_GAME` are ignored.
- After `GAME_ENDED`, further lines are ignored until a new `CREATE_GAME`.
- Repeated turns/steps are suppressed; `GAME_ENDED` is emitted at most once.
- A `PLAYSTATE` is only trusted for terminal values (`WON`, `LOST`, `TIED`) on the
  local hero/player entity; opponents' and minions' play states never decide the
  match result.
- Triples come from increases in the local hero's `PLAYER_TRIPLES` counter. This
  was validated on 17 real games from 2026-12-11: 41 triples across 16 games.
- Rewards are candidates only: the event requires
  `CARDTYPE=BATTLEGROUND_QUEST_REWARD`, `DISCOVER=1`, and a local controller, and
  always carries `selection_confirmed=false`. Candidate disappearance or board
  changes are never treated as a selection.
- Combat damage summaries sample local hero `DAMAGE`/`ARMOR` inside the
  `BACON_IN_COMBAT_PHASE` boundary; health change is the negated `DAMAGE` delta.
  `combat_result` is always `UNKNOWN` and `result_confirmed=false`; incomplete
  sampling produces null fields plus `damage_data_complete=false`.
- Reward candidates and combat damage summaries use `OBSERVED`/`PARTIAL`
  evidence. Confidence measures recognition, not truth of a business conclusion.
- When the log only emits `STATE=COMPLETE`, the result is derived from placement:
  first place is `WON`, every other placement is `LOST`; Battlegrounds has no draw.
- No hero, rank, or MMR is invented. If the log does not identify a hero, the UI
  says "Not identified".

Timestamps are parsed from the log prefix (`D 11:17:33.123`) as local time and
converted to UTC. If the resulting time is more than two hours in the future
(midnight rollover), one day is subtracted.

## Session mapping

- `GAME_STARTED` opens a `game_session` with `source=LOG`, `confidence=0.9` and a
  pending recording. In log mode OBS starts on the first non-snapshot
  `MINION_PURCHASED`; if that never arrives the session closes with a
  never-started recording.
- `GAME_ENDED` marks the start of the result animation; the short delay that
  follows preserves its closing frames. Recording neither waits for a
  `LoadingScreen.log` scene unload nor for the player to click past the result.
  The recorder stops after `capture_post_game_delay_seconds` (default 3 s,
  configurable 0.5–30 s).
- Process exit ends a log session after a 30 second grace period if no
  `GAME_ENDED` arrived; `stop_reason` records the cause.
- If no `Power.log` source is available and `capture_fallback_record` is true, a
  `PROCESS_FALLBACK` session starts `capture_fallback_seconds` after the process
  is first seen. Its confidence is 0.5 and the UI labels it as fallback.

## Privacy

`privacy_keep_raw_lines` controls whether raw log lines are stored in
`game_event.raw_line`. Raw lines may contain player names; keep the setting off
for shared machines. Never publish raw logs.

## Known limits

- The parser understands lifecycle markers, shop purchases/sells/rerolls, local
  hero damage, combat boundaries and damage summaries, and final placement. It
  does not reconstruct full board state, minion stats, per-combat win/loss,
  reward selection, or MMR.
- Rewards: candidate appearances are recognized, but the log has no reliable
  "which reward the local player picked" marker. No selection event is emitted;
  the UI says "selection: unknown".
- Combat: `COMBAT_WON`/`COMBAT_LOST`/`COMBAT_TIED` are not emitted. Health and
  armor deltas are situation statistics, not proof of a combat result.
- The log has no reliable "hero selection locked" marker. Recording uses the
  first live, non-snapshot `MINION_PURCHASED` as a best-effort boundary; historic
  purchases replayed after a late attach do not trigger recording.
- Hearthstone log format is not a stable public API; patterns can change between
  builds. The version string exists so future parsers can coexist.
- `Power.log` can be large during a long session (tens of MB). The tailer is
  incremental, but a full replay is intentionally capped at 8 MB per poll.
