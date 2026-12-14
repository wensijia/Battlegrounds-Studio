from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.models.game import GameEvent, GameSession, Recording
from fastapi.testclient import TestClient

TEMPLATE = "battlegrounds_full_replay"


def _seed(client: TestClient, tmp_path: Path, duration_ms: int = 600_000) -> str:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    started = datetime.now(UTC) - timedelta(seconds=duration_ms / 1000)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"not-a-real-video")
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
                duration_ms=duration_ms,
                source_path=str(source),
                output_path=str(source),
                source="MOCK",
            )
        )
        rows = [
            ("GAME_STARTED", 0, {"turn": 1}),
            ("COMBAT_STARTED", 60_000, {"turn": 3}),
            ("COMBAT_ENDED", 120_000, {"turn": 3}),
            ("MINION_PURCHASED", 200_000, {"turn": 5, "minion_card_id": "BG_1"}),
            ("GAME_ENDED", duration_ms - 10_000, {"result": "LOST", "turn": 12}),
        ]
        for event_type, offset_ms, payload in rows:
            db.add(
                GameEvent(
                    session_id=game.id,
                    event_type=event_type,
                    event_time=started + timedelta(milliseconds=offset_ms),
                    source="POWER_LOG",
                    confidence=0.9,
                    payload_json=payload,
                    parser_version="power-log/test",
                    evidence_level="DIRECT",
                    verification_status="VERIFIED",
                )
            )
        db.commit()
        return game.id


def _use_segmented_template(client: TestClient) -> None:
    detail = client.get(f"/api/v1/videos/templates/{TEMPLATE}").json()["template"]
    detail["speed"]["enabled"] = True
    detail["speed"]["uniform"] = {"enabled": False, "speed": 2.0}
    saved = client.put(f"/api/v1/videos/templates/{TEMPLATE}", json=detail)
    assert saved.status_code == 200, saved.text


def test_playback_plan_generate_get_and_edit(client: TestClient, tmp_path: Path) -> None:
    _use_segmented_template(client)
    session_id = _seed(client, tmp_path)

    created = client.post(
        f"/api/v1/sessions/{session_id}/playback-plan", json={"template_id": TEMPLATE}
    )
    assert created.status_code == 200, created.text
    plan = created.json()
    assert plan["stale"] is False
    assert plan["segments"]
    assert plan["source_duration_ms"] == 600_000
    assert plan["output_duration_ms"] < plan["source_duration_ms"]
    assert any(segment["protected"] for segment in plan["segments"])
    assert any(segment["speed"] > 1.0 for segment in plan["segments"])

    fetched = client.get(
        f"/api/v1/sessions/{session_id}/playback-plan",
        params={"template_id": TEMPLATE},
    )
    assert fetched.status_code == 200
    assert fetched.json()["output_duration_ms"] == plan["output_duration_ms"]

    editable = next(
        segment
        for segment in plan["segments"]
        if not segment["protected"] and segment["segment_type"] == "RECRUIT_NORMAL"
    )
    payload = []
    for segment in plan["segments"]:
        item = {
            "source_start_ms": segment["source_start_ms"],
            "source_end_ms": segment["source_end_ms"],
            "speed": segment["speed"],
            "locked": segment["locked"],
        }
        if segment["index"] == editable["index"]:
            item["speed"] = 2.5
        payload.append(item)

    saved = client.put(
        f"/api/v1/sessions/{session_id}/playback-plan",
        json={"template_id": TEMPLATE, "segments": payload},
    )
    assert saved.status_code == 200, saved.text
    changed = next(
        segment
        for segment in saved.json()["segments"]
        if segment["index"] == editable["index"]
    )
    assert changed["speed"] == 2.5
    assert saved.json()["output_duration_ms"] < plan["output_duration_ms"]

    too_fast = [item.copy() for item in payload]
    too_fast[editable["index"]]["speed"] = 7.5
    rejected = client.put(
        f"/api/v1/sessions/{session_id}/playback-plan",
        json={"template_id": TEMPLATE, "segments": too_fast},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "PLAYBACK_SEGMENT_INVALID"


def test_playback_plan_reports_stale_after_template_change(
    client: TestClient, tmp_path: Path
) -> None:
    session_id = _seed(client, tmp_path)
    client.post(
        f"/api/v1/sessions/{session_id}/playback-plan", json={"template_id": TEMPLATE}
    )

    detail = client.get(f"/api/v1/videos/templates/{TEMPLATE}").json()["template"]
    detail["speed"]["target_duration_ms"] = 480_000
    saved = client.put(f"/api/v1/videos/templates/{TEMPLATE}", json=detail)
    assert saved.status_code == 200, saved.text

    fetched = client.get(
        f"/api/v1/sessions/{session_id}/playback-plan",
        params={"template_id": TEMPLATE},
    )
    assert fetched.status_code == 200
    assert fetched.json()["stale"] is True


def test_task_uses_saved_plan_and_changes_idempotency(
    client: TestClient, tmp_path: Path
) -> None:
    _use_segmented_template(client)
    session_id = _seed(client, tmp_path)
    plan = client.post(
        f"/api/v1/sessions/{session_id}/playback-plan", json={"template_id": TEMPLATE}
    ).json()

    body = {
        "session_id": session_id,
        "task_type": "FULL_MATCH",
        "orientation": "LANDSCAPE",
        "template_id": TEMPLATE,
    }
    first = client.post("/api/v1/videos/tasks", json=body)
    assert first.status_code == 201, first.text
    task = first.json()
    assert task["params_json"]["playback_plan"]["segments"] == len(plan["segments"])
    assert task["params_json"]["playback_plan"]["estimated_output_ms"] == plan[
        "output_duration_ms"
    ]

    duplicate = client.post("/api/v1/videos/tasks", json=body)
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == task["id"]

    editable = next(
        segment
        for segment in plan["segments"]
        if not segment["protected"] and segment["segment_type"] == "RECRUIT_NORMAL"
    )
    segments = [
        {
            "source_start_ms": segment["source_start_ms"],
            "source_end_ms": segment["source_end_ms"],
            "speed": 2.5 if segment["index"] == editable["index"] else segment["speed"],
            "locked": segment["locked"],
        }
        for segment in plan["segments"]
    ]
    client.put(
        f"/api/v1/sessions/{session_id}/playback-plan",
        json={"template_id": TEMPLATE, "segments": segments},
    )
    rerender = client.post("/api/v1/videos/tasks", json=body)
    assert rerender.status_code == 201
    assert rerender.json()["id"] != task["id"]


def test_uniform_speed_plan_via_api(client: TestClient, tmp_path: Path) -> None:
    session_id = _seed(client, tmp_path)
    detail = client.get(f"/api/v1/videos/templates/{TEMPLATE}").json()["template"]
    detail["speed"]["enabled"] = False
    detail["speed"]["uniform"] = {"enabled": True, "speed": 3.0}
    saved = client.put(f"/api/v1/videos/templates/{TEMPLATE}", json=detail)
    assert saved.status_code == 200, saved.text

    summary = next(
        item
        for item in client.get("/api/v1/videos/templates").json()
        if item["id"] == TEMPLATE
    )
    assert summary["speed_uniform_enabled"] is True
    assert summary["speed_uniform_speed"] == 3.0

    created = client.post(
        f"/api/v1/sessions/{session_id}/playback-plan", json={"template_id": TEMPLATE}
    )
    assert created.status_code == 200, created.text
    plan = created.json()
    assert plan["strategy"] == "UNIFORM_SPEED"
    assert len(plan["segments"]) == 1
    assert plan["segments"][0]["speed"] == 3.0
    assert plan["output_duration_ms"] == 211_500

    assert client.delete(f"/api/v1/videos/templates/{TEMPLATE}").status_code == 200


def test_task_bgm_paths_are_persisted_and_change_idempotency(
    client: TestClient, tmp_path: Path
) -> None:
    session_id = _seed(client, tmp_path)
    bgm_a = tmp_path / "bgm-a.mp3"
    bgm_b = tmp_path / "bgm-b.mp3"
    bgm_a.write_bytes(b"bgm-a")
    bgm_b.write_bytes(b"bgm-b")
    body = {
        "session_id": session_id,
        "task_type": "FULL_MATCH",
        "orientation": "LANDSCAPE",
        "template_id": TEMPLATE,
        "bgm_paths": [str(bgm_a)],
    }

    first = client.post("/api/v1/videos/tasks", json=body)
    assert first.status_code == 201, first.text
    task = first.json()
    assert task["params_json"]["bgm_paths"] == [str(bgm_a)]

    same = client.post("/api/v1/videos/tasks", json=body)
    assert same.json()["id"] == task["id"]

    body["bgm_paths"] = [str(bgm_b)]
    changed = client.post("/api/v1/videos/tasks", json=body)
    assert changed.status_code == 201, changed.text
    assert changed.json()["id"] != task["id"]
    assert changed.json()["params_json"]["bgm_paths"] == [str(bgm_b)]


def test_template_change_creates_new_task_without_force(
    client: TestClient, tmp_path: Path
) -> None:
    session_id = _seed(client, tmp_path)
    body = {
        "session_id": session_id,
        "task_type": "FULL_MATCH",
        "orientation": "LANDSCAPE",
        "template_id": TEMPLATE,
    }
    first = client.post("/api/v1/videos/tasks", json=body)
    assert first.status_code == 201, first.text
    original = first.json()

    detail = client.get(f"/api/v1/videos/templates/{TEMPLATE}").json()["template"]
    detail["opening"]["duration_ms"] = 5000
    saved = client.put(f"/api/v1/videos/templates/{TEMPLATE}", json=detail)
    assert saved.status_code == 200, saved.text

    rerendered = client.post("/api/v1/videos/tasks", json=body)
    assert rerendered.status_code == 201, rerendered.text
    assert rerendered.json()["id"] != original["id"]
    assert (
        rerendered.json()["params_json"]["template_hash"]
        != original["params_json"]["template_hash"]
    )
