from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.models.game import GameEvent, GameSession, Recording
from fastapi.testclient import TestClient


def _seed(client: TestClient, settings_duration_ms: int = 60_000) -> tuple[str, str]:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    started = datetime.now(UTC) - timedelta(seconds=30)
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id,
            started_at=started,
            recording_status="COMPLETED",
            analysis_status="PENDING",
            source="LOG",
            confidence=0.9,
        )
        db.add(game)
        db.flush()
        db.add(
            Recording(
                session_id=game.id,
                profile_id=profile_id,
                status="COMPLETED",
                started_at=started,
                duration_ms=settings_duration_ms,
                source="MOCK",
            )
        )
        rows = [
            ("GAME_STARTED", 0, 0.9, {}),
            ("COMBAT_STARTED", 20_000, 0.5, {"turn": 12}),
            ("HERO_DAMAGED", 21_000, 0.8, {"turn": 12, "delta": 12, "damage": 12}),
            (
                "REWARD_CANDIDATES_SHOWN",
                30_000,
                0.6,
                {"selection_confirmed": False, "candidates": [{"card_id": "BG28_Reward_513"}]},
            ),
            ("GAME_ENDED", 50_000, 0.85, {"result": "WON", "turn": 18}),
            ("PLAYER_RESULT", 50_100, 0.85, {"rank": 1, "turn": 18}),
        ]
        for event_type, offset_ms, confidence, payload in rows:
            db.add(
                GameEvent(
                    session_id=game.id,
                    event_type=event_type,
                    event_time=started + timedelta(milliseconds=offset_ms),
                    source="POWER_LOG",
                    confidence=confidence,
                    payload_json=payload,
                    parser_version="power-log/1.3",
                    evidence_level=(
                        "OBSERVED" if event_type == "REWARD_CANDIDATES_SHOWN" else "DIRECT"
                    ),
                    verification_status=(
                        "PARTIAL" if event_type == "REWARD_CANDIDATES_SHOWN" else "VERIFIED"
                    ),
                    raw_reference=f"power.log:{offset_ms}",
                )
            )
        db.commit()
        return game.id, profile_id


def test_analysis_generates_and_edits_segments(client: TestClient) -> None:
    session_id, _ = _seed(client)

    response = client.post(f"/api/v1/sessions/{session_id}/analyze", json={"force": False})
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["status"] == "COMPLETED"

    analysis = client.get(f"/api/v1/sessions/{session_id}/analysis").json()
    assert analysis["analysis_status"] == "COMPLETED"
    assert analysis["run"]["id"] == run["id"]
    assert analysis["highlights"]
    segment = analysis["highlights"][0]
    assert segment["start_ms"] >= 0
    assert segment["end_ms"] <= 60_000
    assert segment["duration_ms"] == segment["end_ms"] - segment["start_ms"]
    assert segment["reason"]

    timeline = client.get(f"/api/v1/sessions/{session_id}/timeline").json()
    assert len(timeline) == 6
    assert all(row["recording_time_ms"] is not None for row in timeline)
    reward = next(row for row in timeline if row["event_type"] == "REWARD_CANDIDATES_SHOWN")
    assert reward["evidence_level"] == "OBSERVED"
    assert reward["verification_status"] == "PARTIAL"
    assert reward["raw_reference"] == "power.log:30000"
    assert reward["payload"]["selection_confirmed"] is False
    key_events = [row for row in timeline if row["is_key"]]
    assert key_events

    edited = client.patch(
        f"/api/v1/highlights/{segment['id']}",
        json={"start_ms": 1000, "end_ms": 9000, "status": "EDITED"},
    )
    assert edited.status_code == 200, edited.text
    updated = edited.json()
    assert updated["start_ms"] == 1000
    assert updated["end_ms"] == 9000
    assert updated["status"] == "EDITED"


def test_analysis_is_idempotent_without_force(client: TestClient) -> None:
    session_id, _ = _seed(client)
    first = client.post(f"/api/v1/sessions/{session_id}/analyze", json={"force": False}).json()
    second = client.post(f"/api/v1/sessions/{session_id}/analyze", json={"force": False}).json()
    assert first["id"] == second["id"]
    forced = client.post(f"/api/v1/sessions/{session_id}/analyze", json={"force": True}).json()
    assert forced["id"] != first["id"]
