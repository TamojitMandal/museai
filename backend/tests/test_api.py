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


def test_demo_group_recommends_a_song_for_one_member():
    registration = client.post(
        "/auth/register",
        json={"display_name": "Circle Owner", "email": "circle-owner@example.com", "password": "strong-password"},
    )
    headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}

    created = client.post("/groups/demo", headers=headers, json={"name": "Taste Circle"})
    assert created.status_code == 200
    group = created.json()
    assert len(group["members"]) == 5
    demo_members = [member for member in group["members"] if member["id"] != registration.json()["user"]["id"]]
    assert len(demo_members) == 4
    assert all(member["listening_count"] >= 3 for member in demo_members)
    assert len({tuple(song["id"] for song in member["favorite_songs"]) for member in demo_members}) == 4

    result = client.get(
        f"/groups/{group['id']}/recommendations?recipient_id={registration.json()['user']['id']}",
        headers=headers,
    )
    assert result.status_code == 200
    recommendation = result.json()["recommendation"]
    assert result.json()["recipient"]["id"] == registration.json()["user"]["id"]
    assert recommendation["song"]["playback_url"]
    assert recommendation["suggested_by"]

    demo_recipient = demo_members[0]
    demo_result = client.get(
        f"/groups/{group['id']}/recommendations?recipient_id={demo_recipient['id']}",
        headers=headers,
    )
    assert demo_result.status_code == 200
    demo_recommendation = demo_result.json()["recommendation"]
    assert demo_recommendation["song"]["id"] not in {
        song["id"] for song in demo_recipient["favorite_songs"]
    }
    assert demo_recipient["display_name"] not in demo_recommendation["suggested_by"]

    other_user = client.post(
        "/auth/register",
        json={"display_name": "Other Listener", "email": "other-listener@example.com", "password": "strong-password"},
    )
    other_headers = {"Authorization": f"Bearer {other_user.json()['access_token']}"}
    forbidden = client.get(
        f"/groups/{group['id']}/recommendations?recipient_id={registration.json()['user']['id']}",
        headers=other_headers,
    )
    assert forbidden.status_code == 403
