from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.domain.enums import GameEventType

_TIMESTAMP_RE = re.compile(r"^[DWEI]\s+(\d{2}):(\d{2}):(\d{2})\.(\d{1,7})")
_TAG_CHANGE_RE = re.compile(r"TAG_CHANGE Entity=(.+?)\s+tag=([A-Z_]+)\s+value=(\S+)")
_BLOCK_START_RE = re.compile(r"BLOCK_START\b.*?BlockType=([A-Z_]+)")
_PLAYER_RE = re.compile(r"Player EntityID=\d+\s+PlayerID=(\d+).*?CardID=([A-Za-z0-9_]+)")
_FULL_ENTITY_CREATE_RE = re.compile(r"FULL_ENTITY - Creating ID=(\d+) CardID=([A-Za-z0-9_]+)")
_FULL_ENTITY_UPDATE_RE = re.compile(
    r"FULL_ENTITY - Updating \[entityName=(.+?) id=(\d+).*?cardId=([A-Za-z0-9_]+)"
)
_TERMINAL_PLAYSTATE = {"WON", "LOST", "TIED"}
_PLACEHOLDER_HERO = "TB_BACONSHOP_HERO_PH"


@dataclass(frozen=True, slots=True)
class ParsedEvent:
    event_type: GameEventType
    payload: dict[str, object] = field(default_factory=dict)
    confidence: float = 0.5
    raw_line: str | None = None


class PowerLogParser:
    """Conservative parser for Hearthstone ``Power.log`` lines.

    Only markers that are stable across game builds are interpreted. Ambiguous
    lines are ignored instead of guessing game facts.
    """

    version = "power-log/1.0"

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

    def feed(self, line: str, now: datetime | None = None) -> list[ParsedEvent]:
        current = now or datetime.now(UTC)
        stripped = line.strip()
        if not stripped:
            return []
        if self.ended and "CREATE_GAME" not in stripped:
            return []
        events: list[ParsedEvent] = []
        event_time = self._event_time(stripped, current)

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
            if self._is_hero_card(card_id):
                self.hero_cards[entity_id] = card_id

        update_match = _FULL_ENTITY_UPDATE_RE.search(stripped)
        if update_match:
            hero_name, hero_entity, hero_card = update_match.groups()
            if self._is_hero_card(hero_card):
                self.hero_cards[int(hero_entity)] = hero_card
                self.hero_names[int(hero_entity)] = hero_name.strip()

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
                if value != self.last_step:
                    self.last_step = value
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
            elif tag == "PLAYSTATE" and value in _TERMINAL_PLAYSTATE:
                if not self.ended:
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

        return events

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
