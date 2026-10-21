from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import storage
from backend.config import settings
from backend.database import Base, get_db
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    test_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(test_engine)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    monkeypatch.setattr(storage, "MP3", lambda path: type("AudioInfo", (), {"info": type("Info", (), {"length": 91.8})()})())

    def override_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(test_engine)


def register(client, kind="listener", name="melody"):
    response = client.post("/api/auth/register", json={"username": name, "email": f"{name}@example.com",
                                                        "password": "a-long-secure-password", "account_type": kind})
    assert response.status_code == 201, response.text
    return response.json()


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("pitch_csrf")}


def test_register_hashes_password_and_duplicate_email_is_rejected(client):
    register(client)
    assert client.get("/api/auth/me").json()["role"] == "listener"
    duplicate = client.post("/api/auth/register", json={"username": "other", "email": "melody@example.com",
                                                         "password": "a-long-secure-password", "account_type": "listener"})
    assert duplicate.status_code == 409


def test_login_logout_and_protected_access(client):
    register(client)
    client.post("/api/auth/logout", headers=csrf(client))
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": "melody@example.com", "password": "wrong-password"}).status_code == 401
    response = client.post("/api/auth/login", json={"email": "melody@example.com", "password": "a-long-secure-password"})
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def upload_track(client, title="Night Garden"):
    register(client, "artist", "artist-one")
    return client.post("/api/songs", data={"title": title, "genre": "Electronic", "description": "After hours",
                                            "rights_confirmed": "true"},
                       files={"audio": ("track.mp3", b"ID3\x04\x00\x00\x00\x00\x00\x00frame-data", "audio/mpeg")}, headers=csrf(client))


def test_artist_upload_and_range_streaming(client):
    response = upload_track(client)
    assert response.status_code == 201, response.text
    song = response.json()
    assert song["duration"] == 91
    updated = client.patch(f"/api/songs/{song['id']}", json={"title": "Updated title", "genre": "Ambient",
                                                               "description": "Updated notes"}, headers=csrf(client))
    assert updated.status_code == 200, updated.text
    assert (updated.json()["title"], updated.json()["genre"], updated.json()["description"]) == (
        "Updated title", "Ambient", "Updated notes")
    streamed = client.get(song["stream_url"], headers={"Range": "bytes=0-4"})
    assert streamed.status_code == 206
    assert streamed.headers["content-range"].startswith("bytes 0-4/")
    assert streamed.content == b"ID3\x04\x00"
    assert client.get(song["stream_url"], headers={"Range": "bytes=1000-"}).status_code == 416


def test_upload_requires_rights_and_artist_role(client):
    register(client, "artist", "upload-artist")
    denied = client.post("/api/songs", data={"title": "No rights", "genre": "Other", "description": "", "rights_confirmed": "false"},
                         files={"audio": ("track.mp3", b"ID3\x04\x00\x00\x00\x00\x00\x00", "audio/mpeg")}, headers=csrf(client))
    assert denied.status_code == 400, denied.text
    register(client, "listener", "listener-two")
    denied_role = client.post("/api/songs", data={"title": "No", "genre": "Other", "description": "", "rights_confirmed": "true"},
                              files={"audio": ("track.mp3", b"ID3\x04\x00\x00\x00\x00\x00\x00", "audio/mpeg")}, headers=csrf(client))
    assert denied_role.status_code == 403


def test_playlist_likes_search_and_ownership(client):
    song_response = upload_track(client)
    song = song_response.json()
    register(client, "listener", "listener-one")
    created = client.post("/api/playlists", json={"name": "Late night", "description": "", "visibility": "private"}, headers=csrf(client))
    assert created.status_code == 201
    playlist_id = created.json()["id"]
    assert client.post(f"/api/playlists/{playlist_id}/songs", json={"song_id": song["id"]}, headers=csrf(client)).status_code == 201
    assert client.get(f"/api/playlists/{playlist_id}").json()["songs"][0]["id"] == song["id"]
    assert client.post(f"/api/library/liked/{song['id']}", headers=csrf(client)).status_code == 201
    assert client.get("/api/library/liked").json()["items"][0]["id"] == song["id"]
    assert client.get("/api/search?q=night").json()["songs"][0]["id"] == song["id"]
    register(client, "listener", "listener-two")
    assert client.get(f"/api/playlists/{playlist_id}").status_code == 403
    assert client.delete(f"/api/playlists/{playlist_id}", headers=csrf(client)).status_code == 403


def test_invalid_audio_signature_is_rejected(client):
    register(client, "artist", "bad-audio-artist")
    response = client.post("/api/songs", data={"title": "Not audio", "genre": "Other", "description": "", "rights_confirmed": "true"},
                           files={"audio": ("fake.mp3", b"not an mp3", "audio/mpeg")}, headers=csrf(client))
    assert response.status_code == 415, response.text

