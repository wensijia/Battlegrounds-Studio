from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.models.game import GameSession
from app.models.video import VideoAsset
from fastapi.testclient import TestClient


def _seed_asset(
    client: TestClient, *, outside: bool = False
) -> tuple[str, Path, Path]:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id,
            started_at=datetime.now(UTC),
            recording_status="COMPLETED",
            analysis_status="PENDING",
            source="LOG",
            confidence=0.9,
        )
        db.add(game)
        db.flush()
        session_id = game.id
        db.commit()

    if outside:
        video = container.settings.data_root.parent / "outside-asset.mp4"
        cover = container.settings.data_root.parent / "outside-cover.png"
    else:
        video = (
            container.settings.videos_dir / profile_id / session_id / "full-match.mp4"
        )
        cover = container.settings.covers_dir / profile_id / session_id / "cover.png"
    video.parent.mkdir(parents=True, exist_ok=True)
    cover.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"video-bytes")
    cover.write_bytes(b"png-bytes")

    with container.session_factory() as db:
        asset = VideoAsset(
            profile_id=profile_id,
            session_id=session_id,
            video_type="FULL_MATCH",
            file_path=str(video),
            cover_path=str(cover),
            file_size=video.stat().st_size,
            quality_status="PASS",
        )
        db.add(asset)
        db.commit()
        asset_id = asset.id
    return asset_id, video, cover


def test_delete_asset_keeps_files_by_default(client: TestClient) -> None:
    asset_id, video, cover = _seed_asset(client)

    response = client.delete(f"/api/v1/videos/assets/{asset_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["files_deleted"] == 0
    assert payload["file_errors"] == []
    assert video.is_file() and cover.is_file()
    assert client.get(f"/api/v1/videos/assets/{asset_id}").status_code == 404


def test_delete_asset_removes_generated_files(client: TestClient) -> None:
    asset_id, video, cover = _seed_asset(client)

    response = client.delete(
        f"/api/v1/videos/assets/{asset_id}", params={"delete_files": True}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["files_deleted"] == 2
    assert payload["file_errors"] == []
    assert not video.exists()
    assert not cover.exists()
    assert client.get("/api/v1/videos/assets").json() == []


def test_delete_asset_refuses_files_outside_output_folders(
    client: TestClient,
) -> None:
    asset_id, video, cover = _seed_asset(client, outside=True)

    response = client.delete(
        f"/api/v1/videos/assets/{asset_id}", params={"delete_files": True}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["files_deleted"] == 0
    assert len(payload["file_errors"]) == 2
    assert video.is_file() and cover.is_file()


def test_delete_missing_asset_is_not_found(client: TestClient) -> None:
    response = client.delete("/api/v1/videos/assets/vid_missing")

    assert response.status_code == 404
