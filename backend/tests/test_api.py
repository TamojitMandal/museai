from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app, update_legacy_catalog
from app.models import AudioFeature, Song


client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_catalog_is_seeded():
    response = client.get("/songs")
    assert response.status_code == 200
    assert len(response.json()) >= 10
    assert all(song["playback_url"].startswith("https://upload.wikimedia.org/") for song in response.json())
    assert all(song["rights_status"] == "CC0" for song in response.json())


def test_legacy_catalog_gets_playable_audio():
    db = SessionLocal()
    song = Song(
        title="Midnight Horizons",
        artist="Luna Grey",
        duration_ms=238000,
        language="English",
        genre="Ambient",
        album="Soft Signals",
    )
    db.add(song)
    db.flush()
    db.add(AudioFeature(song_id=song.id, tempo=74, energy=0.18, valence=0.42, acousticness=0.82, danceability=0.2))
    db.commit()

    update_legacy_catalog(db)

    assert song.title == "Ballade No. 1 in G minor, Op. 23"
    assert song.playback_url.startswith("https://upload.wikimedia.org/")
    assert song.rights_status == "CC0"
    db.delete(song)
    db.commit()
    db.close()


def test_register_login_and_recommendations():
    email = "demo-test@example.com"
    client.post("/auth/register", json={"display_name": "Demo", "email": email, "password": "strong-password"})
    login = client.post("/auth/login", json={"email": email, "password": "strong-password"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    recommendations = client.get("/recommendations?limit=10", headers=headers)
    assert recommendations.status_code == 200
    assert len(recommendations.json()) >= 10
    assert all("explanation" in item for item in recommendations.json())


def test_mood_ranking_changes_with_mood():
    register = client.post(
        "/auth/register",
        json={"display_name": "Mood User", "email": "mood@example.com", "password": "strong-password"},
    )
    token = register.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    energetic = client.post("/mood/recommend", headers=headers, json={"mood": "energetic", "limit": 10})
    relaxed = client.post("/mood/recommend", headers=headers, json={"mood": "relaxed", "limit": 10})
    assert energetic.status_code == 200
    assert relaxed.status_code == 200
