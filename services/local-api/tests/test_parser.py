from __future__ import annotations

from app.agent.parser import PowerLogParser
from app.domain.enums import GameEventType


def test_parser_detects_game_lifecycle() -> None:
    parser = PowerLogParser()
    started = parser.feed("CREATE_GAME")
    assert [event.event_type for event in started] == [GameEventType.GAME_STARTED]
    assert started[0].confidence == 0.9

    turn = parser.feed("TAG_CHANGE Entity=GameEntity tag=TURN value=2")
    assert [event.event_type for event in turn] == [GameEventType.TURN_CHANGED]
    assert turn[0].payload["turn"] == 2

    phase = parser.feed("TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_READY")
    assert [event.event_type for event in phase] == [GameEventType.GAME_PHASE_CHANGED]

    combat = parser.feed("BLOCK_START BlockType=ATTACK Entity=[id=1] EffectCardId=")
    assert [event.event_type for event in combat] == [GameEventType.COMBAT_STARTED]

    hero = parser.feed("Player EntityID=2 PlayerID=1 CardID=HERO_01")
    assert [event.event_type for event in hero] == [GameEventType.HERO_IDENTIFIED]
    assert hero[0].payload["hero_card_id"] == "HERO_01"

    ended = parser.feed(
        "TAG_CHANGE Entity=[entityName=UNKNOWN ENTITY [cardType=INVALID] id=64 zone=PLAY] "
        "tag=PLAYSTATE value=LOST"
    )
    assert [event.event_type for event in ended] == [GameEventType.GAME_ENDED]
    assert ended[0].payload["result"] == "LOST"


def test_parser_attaches_log_timestamp_to_every_lifecycle_event() -> None:
    parser = PowerLogParser()
    started = parser.feed("D 12:00:30.0000000 GameState.DebugPrintPower() - CREATE_GAME")
    hero = parser.feed(
        "D 12:00:30.0000000 GameState.DebugPrintPower() - "
        "Player EntityID=2 PlayerID=1 CardID=HERO_01"
    )
    combat = parser.feed(
        "D 12:00:30.0000000 GameState.DebugPrintPower() - "
        "BLOCK_START BlockType=ATTACK Entity=[id=1] EffectCardId="
    )
    phase = parser.feed(
        "D 12:00:30.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_READY"
    )

    stamps = {
        event.payload["event_time"]
        for event in (started[0], hero[0], combat[0], phase[0])
    }
    assert len(stamps) == 1


def test_parser_ignores_lines_before_game_start() -> None:
    parser = PowerLogParser()
    assert parser.feed("TAG_CHANGE Entity=GameEntity tag=TURN value=1") == []
    assert parser.feed("some unrelated line") == []


def test_parser_handles_state_complete_and_duplicate_end() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    ended = parser.feed("TAG_CHANGE Entity=[id=64] tag=STATE value=COMPLETE")
    assert [event.event_type for event in ended] == [GameEventType.GAME_ENDED]
    assert parser.feed("TAG_CHANGE Entity=[id=64] tag=STATE value=COMPLETE") == []


def test_parser_identifies_battlegrounds_hero_from_entity() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed("FULL_ENTITY - Creating ID=29 CardID=TB_BaconShop_HERO_PH")
    assert parser.feed("TAG_CHANGE Entity=Player#1234 tag=HERO_ENTITY value=29") == []

    parser.feed("FULL_ENTITY - Creating ID=85 CardID=TB_BaconShop_HERO_94")
    parser.feed(
        "FULL_ENTITY - Updating [entityName=提克特斯 id=85 zone=HAND zonePos=1 "
        "cardId=TB_BaconShop_HERO_94 player=3] CardID=TB_BaconShop_HERO_94"
    )
    events = parser.feed("TAG_CHANGE Entity=Player#1234 tag=HERO_ENTITY value=85")
    assert [event.event_type for event in events] == [GameEventType.HERO_IDENTIFIED]
    assert events[0].payload["hero_card_id"] == "TB_BaconShop_HERO_94"
    assert events[0].payload["hero_name"] == "提克特斯"


def test_parser_resets_for_next_game() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed("TAG_CHANGE Entity=GameEntity tag=TURN value=3")
    parser.feed("TAG_CHANGE Entity=[id=64] tag=PLAYSTATE value=WON")
    parser.reset()
    events = parser.feed("CREATE_GAME")
    assert [event.event_type for event in events] == [GameEventType.GAME_STARTED]
    assert parser.turn is None
