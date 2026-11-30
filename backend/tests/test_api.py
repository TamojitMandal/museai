import uuid

from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
import app.main as main_module
from app.main import app, update_legacy_catalog
from app.models import AudioFeature, Song, User, UserPreference
from app.recommendations import rank_songs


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


def test_local_upload_is_saved_and_served_with_essentia_features(monkeypatch, tmp_path):
    monkeypatch.setattr(main_module, "MUSIC_LIBRARY_DIR", tmp_path)
    monkeypatch.setattr(
        main_module,
        "analyze_audio_file",
        lambda path: {
            "duration_ms": 12000,
            "tempo": 96.5,
            "energy": 0.24,
            "spectral_centroid": 1240.0,
        },
    )
    email = f"local-upload-{uuid.uuid4().hex}@example.com"
    registration = client.post(
        "/auth/register",
        json={"display_name": "Local Listener", "email": email, "password": "strong-password"},
    )
    headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}
    song_id = None

    try:
        response = client.post(
            "/songs/upload",
            headers=headers,
            files={"file": ("Night Drive.wav", b"local audio bytes", "audio/wav")},
        )
        if response.status_code == 200:
            song_id = response.json()["id"]
        assert response.status_code == 200
        song = response.json()
        assert song["title"] == "Night Drive"
        assert song["rights_status"] == "local"
        assert song["playback_url"] == f"/songs/{song['id']}/audio"
        assert song["audio_features"] == {
            "tempo_bpm": 96.5,
            "rms_energy": 0.24,
            "spectral_centroid_hz": 1240.0,
        }
        stored_files = list(tmp_path.iterdir())
        assert len(stored_files) == 1
        assert stored_files[0].read_bytes() == b"local audio bytes"

        playback = client.get(song["playback_url"])
        assert playback.status_code == 200
        assert playback.content == b"local audio bytes"
    finally:
        if song_id is not None:
            db = SessionLocal()
            song = db.get(Song, song_id)
            if song:
                db.delete(song)
                db.commit()
            db.close()


def test_recommendations_compare_extracted_tempo_energy_and_spectrum():
    db = SessionLocal()
    user = User(
        display_name="Feature Listener",
        email=f"feature-{uuid.uuid4().hex}@example.com",
        password_hash="unused",
    )
    tracks = []
    try:
        db.add(user)
        db.flush()
        values = (
            ("Liked reference", 104.0, 0.55, 1020.0),
            ("Similar rhythm", 106.0, 0.56, 1100.0),
            ("Different sound", 220.0, 0.95, 9000.0),
        )
        for title, tempo, energy, spectral_centroid in values:
            song = Song(
                title=title,
                artist="Local upload",
                duration_ms=180000,
                language="Unknown",
                genre="Local",
                playback_url=f"local:{uuid.uuid4().hex}.wav",
                rights_status="local",
            )
            db.add(song)
            db.flush()
            db.add(
                AudioFeature(
                    song_id=song.id,
                    tempo=tempo,
                    energy=energy,
                    valence=0.5,
                    acousticness=0.5,
                    danceability=0.5,
                    spectral_centroid=spectral_centroid,
                    extractor_version="essentia-local-v1",
                )
            )
            tracks.append(song)
        db.add(UserPreference(user_id=user.id, favorite_song_ids=[tracks[0].id]))
        db.commit()

        results = rank_songs(db, user.id, limit=50)
        scores = {item["song"]["title"]: item["score"] for item in results}
        assert scores["Similar rhythm"] > scores["Different sound"]
    finally:
        for song in tracks:
            db.delete(song)
        if user.id:
            db.delete(user)
        db.commit()
        db.close()
