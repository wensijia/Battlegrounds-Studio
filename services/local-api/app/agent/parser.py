from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.domain.enums import GameEventType

_TIMESTAMP_RE = re.compile(r"^[DWEI]\s+(\d{2}):(\d{2}):(\d{2})\.(\d{1,7})")
_TAG_CHANGE_RE = re.compile(r"TAG_CHANGE Entity=(.+?)\s+tag=([A-Z_]+)\s+value=(\S+)")
_BLOCK_START_RE = re.compile(r"BLOCK_START\b.*?BlockType=([A-Z_]+)")
_BLOCK_CARD_RE = re.compile(r"\bcardId=([A-Za-z0-9_]+)")
_PLAYER_RE = re.compile(r"Player EntityID=\d+\s+PlayerID=(\d+).*?CardID=([A-Za-z0-9_]+)")
_FULL_ENTITY_CREATE_RE = re.compile(r"FULL_ENTITY - Creating ID=(\d+) CardID=([A-Za-z0-9_]+)")
_FULL_ENTITY_UPDATE_RE = re.compile(
    r"FULL_ENTITY - Updating \[entityName=(.+?) id=(\d+).*?cardId=([A-Za-z0-9_]+)"
)
_SHOW_ENTITY_RE = re.compile(r"SHOW_ENTITY - Updating Entity=(\d+) CardID=([A-Za-z0-9_]+)")
_ENTITY_ID_RE = re.compile(r"\bid=(\d+)")
_ENTITY_PLAIN_ID_RE = re.compile(r"\bEntity=(\d+)\b")
_ENTITY_CARD_RE = re.compile(r"\bcardId=([A-Za-z0-9_]+)")
_ENTITY_NAME_RE = re.compile(r"entityName=(.+?)\s+id=")
_ENTITY_PLAYER_RE = re.compile(r"\bplayer=(\d+)")
_TERMINAL_PLAYSTATE = {"WON", "LOST", "TIED"}
_PLACEHOLDER_HERO = "TB_BACONSHOP_HERO_PH"
_COMBAT_END_STEPS = {"MAIN_READY", "MAIN_START", "MAIN_START_TRIGGERS"}
_PURCHASE_CARD = "TB_BaconShop_DragBuy"
_SELL_CARD = "TB_BaconShop_DragSell"
_REROLL_CARD = "TB_BaconShop_8p_Reroll_Button"


@dataclass(frozen=True, slots=True)
class ParsedEvent:
    event_type: GameEventType
    payload: dict[str, object] = field(default_factory=dict)
    confidence: float = 0.5
    raw_line: str | None = None


@dataclass(frozen=True, slots=True)
class EntityInfo:
    entity_id: int
    card_id: str | None
    name: str | None
    player: int | None


class PowerLogParser:
    """Conservative parser for Hearthstone ``Power.log`` lines.

    Only markers that are stable across game builds are interpreted. Ambiguous
    lines are ignored instead of guessing game facts.
    """

    version = "power-log/1.1"

    def __init__(self) -> None:
        self.active = False
        self.turn: int | None = None
        self.last_step: str | None = None
        self.in_combat = False
        self.ended = False
        self.hero_by_player: dict[int, str] = {}
        self.hero_cards: dict[int, str] = {}
        self.hero_names: dict[int, str] = {}
        self.hero_identified = False
        self.hero_damage: dict[int, int] = {}
        self.local_hero_entity: int | None = None
        self.placements: dict[int, int] = {}
        self.result_emitted = False
        self.cards: dict[int, str] = {}
        self.names: dict[int, str] = {}
        self.players: dict[int, int] = {}
        self.block_depth = 0
        self.action: dict[str, object] | None = None
        self.action_depth = 0

    def reset(self) -> None:
        self.active = False
        self.turn = None
        self.last_step = None
        self.in_combat = False
        self.ended = False
        self.hero_by_player.clear()
        self.hero_cards.clear()
        self.hero_names.clear()
        self.hero_identified = False
        self.hero_damage.clear()
        self.local_hero_entity = None
        self.placements.clear()
        self.result_emitted = False
        self.cards.clear()
        self.names.clear()
        self.players.clear()
        self.block_depth = 0
        self.action = None
        self.action_depth = 0

    def feed(self, line: str, now: datetime | None = None) -> list[ParsedEvent]:
        current = now or datetime.now(UTC)
        stripped = line.strip()
        if not stripped:
            return []
        # GameState.DebugPrintPower and PowerTaskList.DebugPrintPower carry the
        # same actions. Only the GameState stream is interpreted to avoid
        # emitting duplicate purchase/sell/combat events.
        if "PowerTaskList.DebugPrintPower()" in stripped:
            return []
        if self.ended and "CREATE_GAME" not in stripped:
            return []
        events: list[ParsedEvent] = []
        event_time = self._event_time(stripped, current)
        info = self._entity_info(stripped)

        if "CREATE_GAME" in stripped:
            if not self.active:
                self.reset()
                self.active = True
                events.append(
                    ParsedEvent(
                        GameEventType.GAME_STARTED,
                        {"event_time": event_time.isoformat()},
                        0.9,
                        raw_line=stripped,
                    )
                )
            return events

        if not self.active:
            return []

        create_match = _FULL_ENTITY_CREATE_RE.search(stripped)
        if create_match:
            entity_id = int(create_match.group(1))
            card_id = create_match.group(2)
            self.cards[entity_id] = card_id
            if self._is_hero_card(card_id):
                self.hero_cards[entity_id] = card_id

        update_match = _FULL_ENTITY_UPDATE_RE.search(stripped)
        if update_match:
            hero_name, hero_entity, hero_card = update_match.groups()
            if self._is_hero_card(hero_card):
                entity_id = int(hero_entity)
                self.hero_cards[entity_id] = hero_card
                self.hero_names[entity_id] = hero_name.strip()
                self.cards[entity_id] = hero_card

        show_match = _SHOW_ENTITY_RE.search(stripped)
        if show_match:
            entity_id = int(show_match.group(1))
            self.cards[entity_id] = show_match.group(2)
            if info and info.entity_id == entity_id:
                self._remember(info)

        if info:
            self._remember(info)
            if (
                info.player == 1
                and info.card_id
                and self._is_hero_card(info.card_id)
                and self.local_hero_entity is None
            ):
                self.local_hero_entity = info.entity_id

        player_match = _PLAYER_RE.search(stripped)
        if player_match and not self.hero_identified:
            player_id = int(player_match.group(1))
            card_id = player_match.group(2)
            if "HERO" in card_id.upper() and player_id not in self.hero_by_player:
                self.hero_by_player[player_id] = card_id
                self.hero_identified = True
                events.append(
                    ParsedEvent(
                        GameEventType.HERO_IDENTIFIED,
                        {
                            "player_id": player_id,
                            "hero_card_id": card_id,
                            "event_time": event_time.isoformat(),
                        },
                        0.6,
                        raw_line=stripped,
                    )
                )

        block_match = _BLOCK_START_RE.search(stripped)
        if block_match:
            block_type = block_match.group(1)
            self.block_depth += 1
            card_match = _BLOCK_CARD_RE.search(stripped)
            card_id = card_match.group(1) if card_match else None
            self._start_action(block_type, card_id, event_time, stripped, events)
            if block_type in {"ATTACK", "DEATHRATTLE"} and not self.in_combat:
                self.in_combat = True
                events.append(
                    ParsedEvent(
                        GameEventType.COMBAT_STARTED,
                        {
                            "block_type": block_type,
                            "event_time": event_time.isoformat(),
                        },
                        0.5,
                        raw_line=stripped,
                    )
                )

        tag_match = _TAG_CHANGE_RE.search(stripped)
        if tag_match:
            entity = tag_match.group(1).strip()
            tag = tag_match.group(2)
            value = tag_match.group(3)
            if info and info.entity_id:
                self._handle_action_tag(info, tag, value, event_time, stripped, events)
            if tag == "HERO_ENTITY" and not self.hero_identified:
                try:
                    hero_entity = int(value)
                except ValueError:
                    hero_entity = -1
                card_id = self.hero_cards.get(hero_entity)
                if card_id:
                    self.hero_identified = True
                    events.append(
                        ParsedEvent(
                            GameEventType.HERO_IDENTIFIED,
                            {
                                "hero_card_id": card_id,
                                "hero_name": self.hero_names.get(hero_entity),
                                "event_time": event_time.isoformat(),
                            },
                            0.7,
                            raw_line=stripped,
                        )
                    )
            if tag == "DAMAGE":
                self._handle_hero_damage(info, value, event_time, stripped, events)
            if tag == "TURN" and "GameEntity" in entity:
                try:
                    turn = int(value)
                except ValueError:
                    turn = None
                if turn is not None and turn != self.turn:
                    self.turn = turn
                    events.append(
                        ParsedEvent(
                            GameEventType.TURN_CHANGED,
                            {"turn": turn, "event_time": event_time.isoformat()},
                            0.7,
                            raw_line=stripped,
                        )
                    )
            elif tag == "STEP":
                is_new_step = value != self.last_step
                if is_new_step:
                    self.last_step = value
                if value == "MAIN_COMBAT" and not self.in_combat:
                    self.in_combat = True
                    events.append(
                        ParsedEvent(
                            GameEventType.COMBAT_STARTED,
                            {
                                "step": value,
                                "event_time": event_time.isoformat(),
                            },
                            0.6,
                            raw_line=stripped,
                        )
                    )
                if self.in_combat and value in _COMBAT_END_STEPS:
                    self.in_combat = False
                    events.append(
                        ParsedEvent(
                            GameEventType.COMBAT_ENDED,
                            {
                                "step": value,
                                "turn": self.turn,
                                "event_time": event_time.isoformat(),
                            },
                            0.5,
                            raw_line=stripped,
                        )
                    )
                if is_new_step:
                    events.append(
                        ParsedEvent(
                            GameEventType.GAME_PHASE_CHANGED,
                            {
                                "step": value,
                                "turn": self.turn,
                                "event_time": event_time.isoformat(),
                            },
                            0.6,
                            raw_line=stripped,
                        )
                    )
            elif tag == "PLAYER_LEADERBOARD_PLACE":
                self._handle_placement(info, value, event_time, stripped, events)
            elif tag == "PLAYER_ID" and info:
                try:
                    player_id = int(value)
                except ValueError:
                    player_id = -1
                if player_id > 0:
                    self.players[info.entity_id] = player_id
                if player_id == 1:
                    self._emit_placement(info.entity_id, event_time, stripped, events)
            elif tag == "PLAYSTATE" and value in _TERMINAL_PLAYSTATE:
                if not self.ended:
                    if value == "WON" and not self.result_emitted:
                        events.append(
                            ParsedEvent(
                                GameEventType.PLAYER_RESULT,
                                {
                                    "rank": 1,
                                    "result": value,
                                    "event_time": event_time.isoformat(),
                                },
                                0.85,
                                raw_line=stripped,
                            )
                        )
                        self.result_emitted = True
                    self.ended = True
                    self.active = False
                    events.append(
                        ParsedEvent(
                            GameEventType.GAME_ENDED,
                            {
                                "result": value,
                                "event_time": event_time.isoformat(),
                                "ended_by": "PLAYSTATE",
                            },
                            0.85,
                            raw_line=stripped,
                        )
                    )
            elif tag == "STATE" and value == "COMPLETE" and not self.ended:
                self.ended = True
                self.active = False
                events.append(
                    ParsedEvent(
                        GameEventType.GAME_ENDED,
                        {
                            "event_time": event_time.isoformat(),
                            "ended_by": "STATE_COMPLETE",
                        },
                        0.8,
                        raw_line=stripped,
                    )
                )

        if "BLOCK_END" in stripped and "BLOCK_START" not in stripped:
            self.block_depth = max(0, self.block_depth - 1)
            if self.action is not None and self.block_depth < self.action_depth:
                self.action = None

        return events

    def _start_action(
        self,
        block_type: str,
        card_id: str | None,
        event_time: datetime,
        raw_line: str,
        events: list[ParsedEvent],
    ) -> None:
        if block_type != "PLAY" or not card_id:
            return
        if card_id == _REROLL_CARD:
            events.append(
                ParsedEvent(
                    GameEventType.SHOP_REROLLED,
                    {"turn": self.turn, "event_time": event_time.isoformat()},
                    0.75,
                    raw_line=raw_line,
                )
            )
            return
        kind = None
        if card_id == _PURCHASE_CARD:
            kind = "BUY"
        elif card_id == _SELL_CARD:
            kind = "SELL"
        if kind is None:
            return
        self.action = {
            "kind": kind,
            "target": None,
            "controller": None,
            "event_time": event_time,
            "raw_line": raw_line,
        }
        self.action_depth = self.block_depth

    def _handle_action_tag(
        self,
        info: EntityInfo,
        tag: str,
        value: str,
        event_time: datetime,
        raw_line: str,
        events: list[ParsedEvent],
    ) -> None:
        action = self.action
        if action is None:
            return
        if tag == "CARD_TARGET":
            try:
                action["target"] = int(value)
            except ValueError:
                return
            return
        target = action.get("target")
        if target != info.entity_id:
            return
        if tag == "CONTROLLER":
            with contextlib.suppress(ValueError):
                action["controller"] = int(value)
            return
        if tag != "ZONE":
            return
        kind = action.get("kind")
        if kind == "BUY" and value == "HAND" and action.get("controller") in {1, None}:
            events.append(
                ParsedEvent(
                    GameEventType.MINION_PURCHASED,
                    {
                        "minion_entity_id": info.entity_id,
                        "minion_card_id": info.card_id or self.cards.get(info.entity_id),
                        "minion_name": info.name or self.names.get(info.entity_id),
                        "turn": self.turn,
                        "event_time": event_time.isoformat(),
                    },
                    0.8,
                    raw_line=raw_line,
                )
            )
            self.action = None
        elif kind == "SELL" and value == "SETASIDE":
            events.append(
                ParsedEvent(
                    GameEventType.MINION_SOLD,
                    {
                        "minion_entity_id": info.entity_id,
                        "minion_card_id": info.card_id or self.cards.get(info.entity_id),
                        "minion_name": info.name or self.names.get(info.entity_id),
                        "turn": self.turn,
                        "event_time": event_time.isoformat(),
                    },
                    0.8,
                    raw_line=raw_line,
                )
            )
            self.action = None

    def _handle_hero_damage(
        self,
        info: EntityInfo | None,
        value: str,
        event_time: datetime,
        raw_line: str,
        events: list[ParsedEvent],
    ) -> None:
        if info is None:
            return
        if info.entity_id != self.local_hero_entity:
            if info.player != 1 or not info.card_id or not self._is_hero_card(info.card_id):
                return
            self.local_hero_entity = info.entity_id
        try:
            damage = int(value)
        except ValueError:
            return
        previous = self.hero_damage.get(info.entity_id)
        if previous == damage:
            return
        self.hero_damage[info.entity_id] = damage
        events.append(
            ParsedEvent(
                GameEventType.HERO_DAMAGED,
                {
                    "damage": damage,
                    "delta": damage if previous is None else damage - previous,
                    "hero_card_id": info.card_id or self.cards.get(info.entity_id),
                    "hero_name": info.name or self.names.get(info.entity_id),
                    "turn": self.turn,
                    "event_time": event_time.isoformat(),
                },
                0.8,
                raw_line=raw_line,
            )
        )

    def _handle_placement(
        self,
        info: EntityInfo | None,
        value: str,
        event_time: datetime,
        raw_line: str,
        events: list[ParsedEvent],
    ) -> None:
        if info is None:
            return
        try:
            rank = int(value)
        except ValueError:
            return
        if rank <= 0:
            return
        self.placements[info.entity_id] = rank
        if info.player == 1 or self.players.get(info.entity_id) == 1:
            self._emit_placement(info.entity_id, event_time, raw_line, events)

    def _emit_placement(
        self,
        entity_id: int,
        event_time: datetime,
        raw_line: str,
        events: list[ParsedEvent],
    ) -> None:
        if self.result_emitted:
            return
        rank = self.placements.get(entity_id)
        if rank is None:
            return
        self.result_emitted = True
        events.append(
            ParsedEvent(
                GameEventType.PLAYER_RESULT,
                {
                    "rank": rank,
                    "event_time": event_time.isoformat(),
                },
                0.8,
                raw_line=raw_line,
            )
        )

    def _remember(self, info: EntityInfo) -> None:
        if info.card_id:
            self.cards[info.entity_id] = info.card_id
        if info.name:
            self.names[info.entity_id] = info.name
        if info.player is not None:
            self.players[info.entity_id] = info.player

    @staticmethod
    def _entity_info(line: str) -> EntityInfo | None:
        id_match = _ENTITY_ID_RE.search(line) or _ENTITY_PLAIN_ID_RE.search(line)
        if not id_match:
            return None
        card_match = _ENTITY_CARD_RE.search(line)
        name_match = _ENTITY_NAME_RE.search(line)
        player_match = _ENTITY_PLAYER_RE.search(line)
        return EntityInfo(
            entity_id=int(id_match.group(1)),
            card_id=card_match.group(1) if card_match else None,
            name=name_match.group(1).strip() if name_match else None,
            player=int(player_match.group(1)) if player_match else None,
        )

    @staticmethod
    def _is_hero_card(card_id: str) -> bool:
        upper = card_id.upper()
        return "HERO" in upper and upper != _PLACEHOLDER_HERO

    @staticmethod
    def _event_time(line: str, fallback: datetime) -> datetime:
        match = _TIMESTAMP_RE.match(line)
        if not match:
            return fallback
        hour, minute, second, fraction = match.groups()
        micro = int(fraction.ljust(6, "0")[:6])
        local_now = fallback.astimezone()
        candidate = local_now.replace(
            hour=int(hour),
            minute=int(minute),
            second=int(second),
            microsecond=micro,
        )
        if candidate - local_now > timedelta(hours=2):
            candidate -= timedelta(days=1)
        return candidate.astimezone(UTC)
