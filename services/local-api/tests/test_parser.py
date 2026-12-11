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


def test_parser_emits_player_triples_for_local_hero() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintGame() - "
        "PlayerID=7, PlayerName=Alice#1234"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "Player EntityID=20 PlayerID=7 "
        "GameAccountId=[hi=144115211015832391 lo=61456181]"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Creating ID=104 CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Updating [entityName=挂机的阿凯 id=104 zone=HAND zonePos=1 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] "
        "CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    parser.feed(
        "D 11:46:33.7307877 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=Alice#1234 tag=HERO_ENTITY value=104"
    )

    first = parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=挂机的阿凯 id=104 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] tag=PLAYER_TRIPLES value=1"
    )
    assert [event.event_type for event in first] == [GameEventType.TRIPLE_CREATED]
    assert first[0].payload["count"] == 1
    assert first[0].payload["hero_name"] == "挂机的阿凯"

    duplicate = parser.feed(
        "D 11:47:01.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=挂机的阿凯 id=104 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] tag=PLAYER_TRIPLES value=1"
    )
    assert duplicate == []

    opponent = parser.feed(
        "D 11:47:02.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=对手 id=999 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_10 player=2] tag=PLAYER_TRIPLES value=3"
    )
    assert opponent == []


def test_terminal_playstate_ignores_opponents_and_minions() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintGame() - "
        "PlayerID=7, PlayerName=Alice#1234"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "Player EntityID=20 PlayerID=7 "
        "GameAccountId=[hi=144115211015832391 lo=61456181]"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Creating ID=104 CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Updating [entityName=挂机的阿凯 id=104 zone=HAND zonePos=1 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] "
        "CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    parser.feed(
        "D 11:46:33.7307877 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=Alice#1234 tag=HERO_ENTITY value=104"
    )

    opponent = parser.feed(
        "D 11:46:40.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=对手 id=999 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_10 player=2] tag=PLAYSTATE value=LOST"
    )
    assert opponent == []

    local = parser.feed(
        "D 11:46:41.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=挂机的阿凯 id=104 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] tag=PLAYSTATE value=WON"
    )
    assert [event.event_type for event in local] == [
        GameEventType.PLAYER_RESULT,
        GameEventType.GAME_ENDED,
    ]
    assert local[0].payload["rank"] == 1
    assert local[1].payload["result"] == "WON"


def test_state_complete_reports_win_for_first_place() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.local_hero_entity = 104
    parser.local_player_entity = 20
    parser.local_player_id = 7
    parser.feed(
        "TAG_CHANGE Entity=[entityName=挂机的阿凯 id=104 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] "
        "tag=PLAYER_LEADERBOARD_PLACE value=1"
    )
    events = parser.feed("TAG_CHANGE Entity=GameEntity tag=STATE value=COMPLETE")
    assert [event.event_type for event in events] == [
        GameEventType.PLAYER_RESULT,
        GameEventType.GAME_ENDED,
    ]
    assert events[0].payload["rank"] == 1
    assert events[1].payload["result"] == "WON"
    assert events[1].payload["rank"] == 1


def test_parser_emits_purchase_and_sell_from_play_blocks() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed(
        "BLOCK_START BlockType=PLAY Entity=[entityName=拖动购买 id=900 zone=PLAY "
        "zonePos=0 cardId=TB_BaconShop_DragBuy player=1] EffectCardId= "
        "EffectIndex=0 Target=0 SubOption=-1"
    )
    parser.feed(
        "TAG_CHANGE Entity=[entityName=拖动购买 id=900 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_DragBuy player=1] tag=CARD_TARGET value=30176"
    )
    parser.feed("BLOCK_START BlockType=POWER Entity=[id=900] EffectCardId=")
    parser.feed(
        "TAG_CHANGE Entity=[entityName=复活的骑兵 id=30176 zone=PLAY zonePos=4 "
        "cardId=BG25_001 player=1] tag=CONTROLLER value=1"
    )
    bought = parser.feed(
        "TAG_CHANGE Entity=[entityName=复活的骑兵 id=30176 zone=PLAY zonePos=4 "
        "cardId=BG25_001 player=1] tag=ZONE value=HAND"
    )
    assert [event.event_type for event in bought] == [GameEventType.MINION_PURCHASED]
    assert bought[0].payload["minion_card_id"] == "BG25_001"
    assert bought[0].payload["minion_name"] == "复活的骑兵"

    parser.feed(
        "BLOCK_START BlockType=PLAY Entity=[entityName=拖动随从将其出售 id=901 zone=PLAY "
        "zonePos=0 cardId=TB_BaconShop_DragSell player=1] EffectCardId="
    )
    parser.feed(
        "TAG_CHANGE Entity=[entityName=拖动随从将其出售 id=901 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_DragSell player=1] tag=CARD_TARGET value=24758"
    )
    parser.feed("BLOCK_START BlockType=POWER Entity=[id=901]")
    sold = parser.feed(
        "TAG_CHANGE Entity=[entityName=绿色多彩幼龙 id=24758 zone=PLAY zonePos=4 "
        "cardId=BG34_636t player=1] tag=ZONE value=SETASIDE"
    )
    assert [event.event_type for event in sold] == [GameEventType.MINION_SOLD]
    assert sold[0].payload["minion_card_id"] == "BG34_636t"


def test_parser_emits_combat_end_on_step_transition() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    started = parser.feed("BLOCK_START BlockType=ATTACK Entity=[id=1]")
    assert [event.event_type for event in started] == [GameEventType.COMBAT_STARTED]
    ended = parser.feed("TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_READY")
    assert [event.event_type for event in ended][0] == GameEventType.COMBAT_ENDED


def test_parser_emits_hero_damage_for_local_hero() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    damaged = parser.feed(
        "TAG_CHANGE Entity=[entityName=伊特努丝 id=74 zone=PLAY zonePos=0 "
        "cardId=BG37_HERO_301 player=1] tag=DAMAGE value=12"
    )
    assert [event.event_type for event in damaged] == [GameEventType.HERO_DAMAGED]
    assert damaged[0].payload["delta"] == 12
    assert parser.feed(
        "TAG_CHANGE Entity=[entityName=伊特努丝 id=74 zone=PLAY zonePos=0 "
        "cardId=BG37_HERO_301 player=1] tag=DAMAGE value=12"
    ) == []


def test_parser_buffers_placement_until_local_player_is_known() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    placement = parser.feed("TAG_CHANGE Entity=33492 tag=PLAYER_LEADERBOARD_PLACE value=2")
    assert placement == []
    parser.feed("TAG_CHANGE Entity=33492 tag=PLAYER_ID value=1")
    result = parser.feed("TAG_CHANGE Entity=GameEntity tag=STATE value=COMPLETE")
    assert [event.event_type for event in result] == [
        GameEventType.PLAYER_RESULT,
        GameEventType.GAME_ENDED,
    ]
    assert result[0].payload["rank"] == 2


def test_parser_treats_win_as_first_place() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    events = parser.feed("TAG_CHANGE Entity=[id=64] tag=PLAYSTATE value=WON")
    assert [event.event_type for event in events] == [
        GameEventType.PLAYER_RESULT,
        GameEventType.GAME_ENDED,
    ]
    assert events[0].payload["rank"] == 1


def test_parser_ignores_duplicate_powertasklist_stream() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    assert (
        parser.feed(
            "D 12:00:00.0000000 PowerTaskList.DebugPrintPower() - "
            "BLOCK_START BlockType=ATTACK Entity=[id=1]"
        )
        == []
    )


def test_parser_resets_for_next_game() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed("TAG_CHANGE Entity=GameEntity tag=TURN value=3")
    parser.feed("TAG_CHANGE Entity=[id=64] tag=PLAYSTATE value=WON")
    parser.reset()
    events = parser.feed("CREATE_GAME")
    assert [event.event_type for event in events] == [GameEventType.GAME_STARTED]
    assert parser.turn is None


def test_parser_uses_account_id_to_find_local_seat_and_hero() -> None:
    parser = PowerLogParser()
    parser.feed("CREATE_GAME")
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintGame() - "
        "PlayerID=7, PlayerName=Alice#1234"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "Player EntityID=20 PlayerID=7 "
        "GameAccountId=[hi=144115211015832391 lo=61456181]"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Creating ID=104 CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    parser.feed(
        "D 11:45:49.1118657 GameState.DebugPrintPower() - "
        "FULL_ENTITY - Updating [entityName=挂机的阿凯 id=104 zone=HAND zonePos=1 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] "
        "CardID=TB_BaconShop_HERO_16_SKIN_I"
    )
    events = parser.feed(
        "D 11:46:33.7307877 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=Alice#1234 tag=HERO_ENTITY value=104"
    )
    assert [event.event_type for event in events] == [GameEventType.HERO_IDENTIFIED]
    assert events[0].payload["hero_name"] == "挂机的阿凯"
    assert events[0].payload["hero_card_id"] == "TB_BaconShop_HERO_16_SKIN_I"
    assert parser.local_player_id == 7
    assert parser.local_hero_entity == 104

    parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "BLOCK_START BlockType=PLAY Entity=[entityName=拖动购买 id=900 zone=PLAY "
        "zonePos=0 cardId=TB_BaconShop_DragBuy player=7] EffectCardId="
    )
    parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=拖动购买 id=900 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_DragBuy player=7] tag=CARD_TARGET value=30176"
    )
    parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "BLOCK_START BlockType=POWER Entity=[id=900]"
    )
    parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=复活的骑兵 id=30176 zone=PLAY zonePos=4 "
        "cardId=BG25_001 player=7] tag=CONTROLLER value=7"
    )
    bought = parser.feed(
        "D 11:47:00.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=复活的骑兵 id=30176 zone=PLAY zonePos=4 "
        "cardId=BG25_001 player=7] tag=ZONE value=HAND"
    )
    assert [event.event_type for event in bought] == [GameEventType.MINION_PURCHASED]

    damaged = parser.feed(
        "D 11:48:00.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[entityName=挂机的阿凯 id=104 zone=PLAY zonePos=0 "
        "cardId=TB_BaconShop_HERO_16_SKIN_I player=7] tag=DAMAGE value=5"
    )
    assert [event.event_type for event in damaged] == [GameEventType.HERO_DAMAGED]
    assert damaged[0].payload["delta"] == 5


def test_parser_marks_reconnect_snapshot_until_next_action() -> None:
    parser = PowerLogParser()
    parser.feed("D 11:00:00.0000000 GameState.DebugPrintPower() - CREATE_GAME")
    parser.feed(
        "D 11:00:01.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=TURN value=1"
    )
    assert (
        parser.feed(
            "D 11:05:00.0000000 GameState.DebugPrintPower() - CREATE_GAME"
        )
        == []
    )
    snapshot = parser.feed(
        "D 11:05:00.5000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"
    )
    assert snapshot
    assert all(event.payload.get("snapshot") is True for event in snapshot)
    assert all(event.confidence <= 0.4 for event in snapshot)
    parser.feed(
        "D 11:05:01.0000000 GameState.DebugPrintPower() - "
        "BLOCK_START BlockType=PLAY Entity=[id=1]"
    )
    live = parser.feed(
        "D 11:05:02.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=TURN value=2"
    )
    assert live
    assert not any(event.payload.get("snapshot") for event in live)


def _local_player(parser: PowerLogParser) -> None:
    parser.feed("D 12:00:00.0000000 GameState.DebugPrintPower() - CREATE_GAME")
    parser.feed(
        "D 12:00:00.1000000 GameState.DebugPrintPower() - "
        "Player EntityID=2 PlayerID=1 GameAccountId=[hi=144115211015832391 lo=61456181]"
    )
    parser.feed(
        "D 12:00:00.2000000 GameState.DebugPrintPower() - "
        "Player EntityID=2 PlayerID=1 CardID=HERO_01"
    )


def _reward(parser: PowerLogParser, entity_id: int, card_id: str, controller: int = 1) -> None:
    parser.feed(
        f"D 12:00:01.0000000 GameState.DebugPrintPower() - "
        f"FULL_ENTITY - Creating ID={entity_id} CardID={card_id}"
    )
    parser.feed(
        "D 12:00:01.0000000 GameState.DebugPrintPower() - "
        f"        tag=CONTROLLER value={controller}"
    )
    parser.feed(
        "D 12:00:01.0000000 GameState.DebugPrintPower() - "
        "tag=CARDTYPE value=BATTLEGROUND_QUEST_REWARD"
    )
    parser.feed(
        "D 12:00:01.0000000 GameState.DebugPrintPower() -         tag=DISCOVER value=1"
    )


def test_parser_emits_reward_candidates_without_claiming_selection() -> None:
    parser = PowerLogParser()
    _local_player(parser)
    _reward(parser, 100, "BG28_Reward_513")
    _reward(parser, 101, "BG24_Reward_134")
    _reward(parser, 102, "BG27_Reward_504")
    events = parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=TURN value=2"
    )
    rewards = [
        event for event in events if event.event_type is GameEventType.REWARD_CANDIDATES_SHOWN
    ]
    assert len(rewards) == 1
    payload = rewards[0].payload
    assert len(payload["candidates"]) == 3
    assert payload["selection_confirmed"] is False
    assert rewards[0].evidence_level == "OBSERVED"
    assert rewards[0].verification_status == "PARTIAL"
    assert rewards[0].confidence <= 0.6


def test_parser_reward_disappearance_is_not_a_selection() -> None:
    parser = PowerLogParser()
    _local_player(parser)
    _reward(parser, 100, "BG28_Reward_513")
    parser.feed(
        "D 12:00:02.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[id=100] tag=ZONE value=REMOVEDFROMGAME"
    )
    events = parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=TURN value=2"
    )
    rewards = [
        event for event in events if event.event_type is GameEventType.REWARD_CANDIDATES_SHOWN
    ]
    assert rewards
    assert rewards[0].payload["selection_confirmed"] is False


def test_parser_ignores_opponent_reward_candidates() -> None:
    parser = PowerLogParser()
    _local_player(parser)
    _reward(parser, 100, "BG28_Reward_513", controller=5)
    events = parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=TURN value=2"
    )
    assert all(
        event.event_type is not GameEventType.REWARD_CANDIDATES_SHOWN for event in events
    )


def _combat_game(parser: PowerLogParser) -> None:
    _local_player(parser)
    for tag, value in (("DAMAGE", "0"), ("HEALTH", "30"), ("ARMOR", "0")):
        parser.feed(
            f"D 12:00:01.0000000 GameState.DebugPrintPower() - "
            f"TAG_CHANGE Entity=[id=2] tag={tag} value={value}"
        )
    started = parser.feed(
        "D 12:00:02.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=1"
    )
    assert [event.event_type for event in started] == [GameEventType.COMBAT_STARTED]


def test_parser_combat_damage_summary_is_observed_and_result_unknown() -> None:
    parser = PowerLogParser()
    _combat_game(parser)
    parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=0"
    )
    for tag, value in (("DAMAGE", "5"), ("HEALTH", "25"), ("ARMOR", "2")):
        parser.feed(
            f"D 12:00:04.5000000 GameState.DebugPrintPower() - "
            f"TAG_CHANGE Entity=[id=2] tag={tag} value={value}"
        )
    ended = parser.feed(
        "D 12:00:05.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"
    )
    summary = next(
        event for event in ended if event.event_type is GameEventType.COMBAT_DAMAGE_SUMMARY
    )
    assert summary.payload["local_hero_damage_delta"] == 5
    assert summary.payload["local_hero_health_delta"] == -5
    assert summary.payload["local_hero_armor_delta"] == 2
    assert summary.payload["damage_data_complete"] is True
    assert summary.payload["combat_result"] == "UNKNOWN"
    assert summary.payload["result_confirmed"] is False
    assert summary.evidence_level == "OBSERVED"


def test_parser_combat_summary_excludes_out_of_combat_changes() -> None:
    parser = PowerLogParser()
    _combat_game(parser)
    parser.feed(
        "D 12:00:03.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[id=2] tag=DAMAGE value=5"
    )
    first_end = parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=0"
    )
    assert all(
        event.event_type is not GameEventType.COMBAT_DAMAGE_SUMMARY for event in first_end
    )
    first_summary = parser.feed(
        "D 12:00:05.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"
    )
    first = next(
        event for event in first_summary if event.event_type is GameEventType.COMBAT_DAMAGE_SUMMARY
    )
    assert first.payload["local_hero_damage_delta"] == 5

    # Out-of-combat damage must not leak into the next combat's snapshot.
    parser.feed(
        "D 12:00:06.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=[id=2] tag=DAMAGE value=9"
    )
    parser.feed(
        "D 12:00:07.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=1"
    )
    parser.feed(
        "D 12:00:08.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=0"
    )
    second_summary = parser.feed(
        "D 12:00:09.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"
    )
    second = next(
        event for event in second_summary if event.event_type is GameEventType.COMBAT_DAMAGE_SUMMARY
    )
    assert second.payload["local_hero_damage_delta"] == 0
    assert second.payload["damage_data_complete"] is True


def test_parser_combat_summary_keeps_missing_samples_null() -> None:
    parser = PowerLogParser()
    _local_player(parser)
    parser.feed(
        "D 12:00:02.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=1"
    )
    parser.feed(
        "D 12:00:03.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=BACON_IN_COMBAT_PHASE value=0"
    )
    ended = parser.feed(
        "D 12:00:04.0000000 GameState.DebugPrintPower() - "
        "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"
    )
    summary = next(
        event for event in ended if event.event_type is GameEventType.COMBAT_DAMAGE_SUMMARY
    )
    assert summary.payload["damage_data_complete"] is False
    assert summary.payload["local_hero_damage_delta"] is None
    assert summary.payload["local_hero_armor_delta"] is None
