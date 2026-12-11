from __future__ import annotations

from app.models import GameSession, Recording
from app.models.base import utcnow
from fastapi.testclient import TestClient


def test_health_reports_database_and_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["agent_running"] is False
    assert response.headers["X-Request-ID"].startswith("req_")


def test_error_envelope_for_unknown_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["request_id"]


def test_default_profile_is_seeded(client: TestClient) -> None:
    response = client.get("/api/v1/profiles")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["display_name"] == "Player 1"
    assert items[0]["is_active"] is True


def test_profile_crud_and_validation(client: TestClient) -> None:
    created = client.post("/api/v1/profiles", json={"display_name": "Alice"})
    assert created.status_code == 201
    profile = created.json()
    assert profile["display_name"] == "Alice"

    duplicate = client.post("/api/v1/profiles", json={"display_name": "alice"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "PROFILE_NAME_TAKEN"

    invalid = client.post("/api/v1/profiles", json={"display_name": "   "})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    updated = client.patch(f"/api/v1/profiles/{profile['id']}", json={"display_name": "Alice B"})
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Alice B"

    activated = client.post(f"/api/v1/profiles/{profile['id']}/activate")
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True


def test_sessions_are_isolated_per_profile(client: TestClient) -> None:
    alice = client.post("/api/v1/profiles", json={"display_name": "Alice"}).json()
    bob = client.post("/api/v1/profiles", json={"display_name": "Bob"}).json()
    carol = client.post("/api/v1/profiles", json={"display_name": "Carol"}).json()
    container = client.app.state.container

    with container.session_factory() as session:
        alice_session = GameSession(profile_id=alice["id"], started_at=utcnow())
        session.add_all(
            [
                alice_session,
                GameSession(profile_id=bob["id"], started_at=utcnow()),
                GameSession(profile_id=carol["id"], started_at=utcnow()),
            ]
        )
        session.commit()
        alice_session_id = alice_session.id

    client.post(f"/api/v1/profiles/{alice['id']}/activate")
    response = client.get("/api/v1/sessions")
    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "1"
    items = response.json()
    assert len(items) == 1
    assert items[0]["profile_id"] == alice["id"]

    client.post(f"/api/v1/profiles/{bob['id']}/activate")
    response = client.get("/api/v1/sessions")
    assert response.headers["X-Total-Count"] == "1"
    assert response.json()[0]["profile_id"] == bob["id"]
    # Another profile's session must not be readable by id.
    assert client.get(f"/api/v1/sessions/{alice_session_id}").status_code == 404

    client.post(f"/api/v1/profiles/{carol['id']}/activate")
    response = client.get("/api/v1/sessions")
    assert response.headers["X-Total-Count"] == "1"
    assert response.json()[0]["profile_id"] == carol["id"]


def test_obs_password_is_stored_without_echo(client: TestClient) -> None:
    stored = client.put(
        "/api/v1/agent/obs/password", json={"password": "s3cret-value"}
    )
    assert stored.status_code == 200
    body = stored.json()
    assert body["stored"] is True
    assert body["secret_name"] == "obs.websocket_password"
    assert "s3cret-value" not in stored.text

    cleared = client.put("/api/v1/agent/obs/password", json={"password": ""})
    assert cleared.status_code == 200
    assert cleared.json()["stored"] is False


def test_config_patch_persists_across_instances(client: TestClient) -> None:
    initial = client.get("/api/v1/config").json()["values"]
    assert initial["ui_theme"] == "dark"
    assert initial["capture_fallback_seconds"] == 20

    patched = client.patch(
        "/api/v1/config",
        json={"ui_theme": "light", "capture_fallback_seconds": 30},
    )
    assert patched.status_code == 200
    assert patched.json()["values"]["ui_theme"] == "light"

    configured = client.get("/api/v1/config").json()["values"]
    assert configured["ui_theme"] == "light"
    assert configured["capture_fallback_seconds"] == 30


def test_config_rejects_invalid_log_dir(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/config", json={"capture_log_dir": "relative/path/does/not/exist"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] in {"INVALID_LOG_DIR", "PATH_OUTSIDE_DATA_ROOT"}


def test_dashboard_warns_when_agent_is_disabled(client: TestClient) -> None:
    dashboard = client.get("/api/v1/dashboard").json()
    assert dashboard["profile"]["display_name"] == "Player 1"
    assert any(warning["code"] == "AGENT_DISABLED" for warning in dashboard["warnings"])


def test_directories_are_reported(client: TestClient) -> None:
    response = client.get("/api/v1/system/directories")
    assert response.status_code == 200
    body = response.json()
    assert body["data_root"]
    keys = {item["key"] for item in body["directories"]}
    assert {
        "data_root",
        "logs",
        "recordings",
        "videos",
        "covers",
        "profiles",
        "secrets",
    }.issubset(keys)


def test_delete_session_hides_it_without_touching_files(client: TestClient) -> None:
    container = client.app.state.container
    profile = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as session:
        row = GameSession(profile_id=profile, started_at=utcnow())
        session.add(row)
        session.commit()
        session_id = row.id

    deleted = client.delete(f"/api/v1/sessions/{session_id}")
    assert deleted.status_code == 200
    assert deleted.json()["files_deleted"] == 0
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404
    assert client.get("/api/v1/sessions").headers["X-Total-Count"] == "0"
    assert client.delete(f"/api/v1/sessions/{session_id}").status_code == 404


def test_delete_session_can_remove_recording_file(client: TestClient, tmp_path) -> None:
    container = client.app.state.container
    profile = client.get("/api/v1/profiles").json()["active_profile_id"]
    video = tmp_path / "recording.mkv"
    video.write_bytes(b"video")
    with container.session_factory() as session:
        row = GameSession(profile_id=profile, started_at=utcnow())
        session.add(row)
        session.flush()
        session.add(
            Recording(
                profile_id=profile,
                session_id=row.id,
                output_path=str(video),
                source="OBS",
                status="COMPLETED",
            )
        )
        session.commit()
        session_id = row.id

    deleted = client.delete(f"/api/v1/sessions/{session_id}?delete_files=true")
    assert deleted.status_code == 200
    assert deleted.json()["files_deleted"] == 1
    assert not video.exists()


def test_logs_endpoint_parses_and_filters(client: TestClient) -> None:
    settings = client.app.state.container.settings
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    (settings.logs_dir / "app.log").write_text(
        '{"timestamp":"2026-12-11T03:00:00Z","level":"info","event":"agent_started","logger":"app.agent"}\n'
        '{"timestamp":"2026-12-11T03:00:01Z","level":"error","event":"obs_failed","logger":"app.obs","detail":"boom"}\n',
        encoding="utf-8",
    )
    response = client.get("/api/v1/logs", params={"level": "ERROR", "q": "boom"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["entries"][0]["event"] == "obs_failed"
    assert payload["entries"][0]["level"] == "error"
