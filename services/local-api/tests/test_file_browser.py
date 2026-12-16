from __future__ import annotations

from pathlib import Path

import pytest
from app.services import file_browser
from fastapi.testclient import TestClient


def _music_dir(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    music.mkdir()
    (music / "album").mkdir()
    (music / "song.mp3").write_bytes(b"mp3")
    (music / "track.WAV").write_bytes(b"wav")
    (music / "notes.txt").write_bytes(b"text")
    return music


def test_browse_lists_directories_and_audio_files(
    client: TestClient, tmp_path: Path
) -> None:
    music = _music_dir(tmp_path)

    response = client.get("/api/v1/system/browse", params={"path": str(music)})

    assert response.status_code == 200
    payload = response.json()
    assert payload["path"] == str(music.resolve())
    assert [item["name"] for item in payload["directories"]] == ["album"]
    assert [item["name"] for item in payload["files"]] == ["song.mp3", "track.WAV"]
    assert payload["files"][0]["size"] == 3
    assert payload["parent"] == str(tmp_path.resolve())


def test_browse_file_path_lists_its_folder(client: TestClient, tmp_path: Path) -> None:
    music = _music_dir(tmp_path)

    response = client.get(
        "/api/v1/system/browse", params={"path": str(music / "song.mp3")}
    )

    assert response.status_code == 200
    assert response.json()["path"] == str(music.resolve())


def test_browse_filters_by_requested_extensions(
    client: TestClient, tmp_path: Path
) -> None:
    music = _music_dir(tmp_path)
    (music / "sample.flac").write_bytes(b"flac")

    response = client.get(
        "/api/v1/system/browse",
        params={"path": str(music), "extensions": ".flac,ogg"},
    )

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["files"]] == ["sample.flac"]


def test_browse_rejects_missing_directory(client: TestClient, tmp_path: Path) -> None:
    response = client.get(
        "/api/v1/system/browse", params={"path": str(tmp_path / "missing")}
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PATH_OUTSIDE_DATA_ROOT"


def test_browse_rejects_relative_path(client: TestClient) -> None:
    response = client.get("/api/v1/system/browse", params={"path": "music"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PATH_OUTSIDE_DATA_ROOT"


def test_list_drives_formats_and_sorts_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(file_browser, "_drive_roots", lambda: ["D:\\", "c:\\"])
    metadata = {
        "D:\\": ("removable", "USB"),
        "c:\\": ("fixed", "System"),
    }
    monkeypatch.setattr(
        file_browser, "_drive_metadata", lambda root: metadata.get(root, ("unknown", ""))
    )

    drives = file_browser.list_drives()

    assert [drive.name for drive in drives] == ["c:", "D:"]
    assert [drive.path for drive in drives] == ["c:\\", "D:\\"]
    assert [drive.label for drive in drives] == ["System", "USB"]
    assert [drive.kind for drive in drives] == ["fixed", "removable"]


def test_drives_endpoint_returns_drive_list(client: TestClient) -> None:
    response = client.get("/api/v1/system/drives")

    assert response.status_code == 200
    drives = response.json()["drives"]
    assert isinstance(drives, list)
    for drive in drives:
        assert set(drive) == {"name", "path", "label", "kind"}
        assert drive["name"]
        assert drive["path"].endswith(("\\", "/"))
        assert isinstance(drive["label"], str)
        assert drive["kind"]
