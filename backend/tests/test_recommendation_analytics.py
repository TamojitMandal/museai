import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app.database import SessionLocal
from app.main import app
from app.models import ListeningEvent, User


client = TestClient(app)


def register_user(name: str) -> dict:
    email = f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex}@example.com"
    response = client.post(
        "/auth/register",
        json={"display_name": name, "email": email, "password": "strong-password"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_recommendations_expose_real_score_components_and_validate_weights():
    headers = register_user("Recommendation Analyst")
    songs = client.get("/songs?limit=10").json()
    feedback = client.post(
        "/feedback",
        headers=headers,
        json={"song_id": songs[0]["id"], "event_type": "like"},
    )
    assert feedback.status_code == 200

    response = client.get(
        "/recommendations?limit=5&content_weight=0.7&collaborative_weight=0.3",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()
    item = response.json()[0]
    assert item["song"]["id"] != songs[0]["id"]
    assert item["score_breakdown"]["weighted_individual"] == pytest.approx(
        item["content_similarity"] * 0.7, abs=0.00011
    )
    assert item["score"] == item["score_breakdown"]["final_score"]
    assert "diversity_adjustment" in item["score_breakdown"]
    assert "explanation" in item
    assert client.get(
        "/recommendations?content_weight=0&collaborative_weight=0",
        headers=headers,
    ).status_code == 422


def test_listening_analytics_uses_saved_events_and_requires_authentication():
    headers = register_user("Listening Analyst")
    song = client.get("/songs?limit=1").json()[0]
    recorded = client.post(
        "/playback/events",
        headers=headers,
        json={"song_id": song["id"], "event_type": "play", "played_ms": 18000},
    )
    liked = client.post(
        "/feedback",
        headers=headers,
        json={"song_id": song["id"], "event_type": "like"},
    )
    assert recorded.status_code == liked.status_code == 200

    stats = client.get("/analytics/listening", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["total_songs_played"] == 1
    assert stats.json()["total_listening_ms"] == 18000
    assert stats.json()["unique_songs_listened"] == 1
    assert stats.json()["likes"] == 1
    assert client.get("/analytics/listening").status_code == 401


def test_collaborative_analysis_anonymizes_peer_identity_and_reports_similarity():
    first = register_user("First Analyst")
    second = register_user("Second Analyst")
    songs = client.get("/songs?limit=3").json()
    for headers in (first, second):
        for song in songs[:2]:
            response = client.post(
                "/feedback",
                headers=headers,
                json={"song_id": song["id"], "event_type": "like"},
            )
            assert response.status_code == 200

    analytics = client.get("/analytics/collaborative", headers=first).json()
    assert analytics["similar_users"]
    assert analytics["similar_users"][0]["label"] == "Listener 1"
    assert analytics["similar_users"][0]["similarity"] > 0
    serialized = str(analytics)
    assert "example.com" not in serialized
    assert "Second Analyst" not in serialized
    assert "own_interaction_matrix" in analytics


def test_evaluation_never_reports_unmeasured_performance_as_real():
    headers = register_user("Research Analyst")
    response = client.get("/analytics/evaluation", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_data"
    assert response.json()["metrics"] is None
    assert "held-out" in response.json()["message"]


def test_evaluation_uses_chronological_held_out_interactions():
    headers = register_user("Evaluation Listener 1")
    db = SessionLocal()
    created_users = []
    try:
        primary = db.query(User).filter(User.display_name == "Evaluation Listener 1").one()
        created_users.append(primary)
        for index in range(2, 6):
            user = User(
                display_name=f"Evaluation Listener {index}",
                email=f"evaluation-{uuid.uuid4().hex}@example.com",
                password_hash="unused",
            )
            db.add(user)
            db.flush()
            created_users.append(user)
        song_ids = [song["id"] for song in client.get("/songs?limit=8").json()]
        start = datetime.now(timezone.utc).replace(tzinfo=None)
        for user_index, user in enumerate(created_users):
            for position, song_id in enumerate(song_ids):
                db.add(ListeningEvent(
                    user_id=user.id,
                    song_id=song_id,
                    event_type="like",
                    occurred_at=start + timedelta(seconds=user_index * 10 + position),
                ))
        db.commit()
        response = client.get("/analytics/evaluation", headers=headers)
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "evaluated"
        assert result["metrics"]["popularity"]["precision_at_5"] >= 0
        assert len(result["models"]) == 5
        assert result["validation_weights"]["content"] in (0.4, 0.6, 0.8)
    finally:
        for user in created_users:
            if user:
                db.delete(user)
        db.commit()
        db.close()


def test_synthetic_experiment_compares_models_without_persisting_events():
    headers = register_user("Experiment Researcher")
    songs = client.get("/songs?limit=4").json()
    before = client.get("/analytics/listening", headers=headers).json()["event_count"]
    response = client.post(
        "/experiments/simulate",
        headers=headers,
        json={
            "target_user_id": "target",
            "content_weight": 0.6,
            "collaborative_weight": 0.4,
            "users": [
                {
                    "id": "target",
                    "display_name": "Synthetic Target",
                    "favorite_genres": [songs[0]["genre"]],
                    "interactions": [
                        {"song_id": songs[0]["id"], "event_type": "like"},
                        {"song_id": songs[1]["id"], "event_type": "completed", "played_ms": songs[1]["duration_ms"]},
                    ],
                },
                {
                    "id": "neighbor",
                    "display_name": "Synthetic Neighbor",
                    "interactions": [
                        {"song_id": songs[1]["id"], "event_type": "like"},
                        {"song_id": songs[2]["id"], "event_type": "replay"},
                    ],
                },
            ],
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["classification"].startswith("SYNTHETIC")
    assert result["similar_users"][0]["user"] == "Synthetic Neighbor"
    assert result["recommendations"]["individual"]
    assert result["recommendations"]["item_based"]
    assert result["recommendations"]["hybrid"]
    assert len(result["interaction_matrix"]) == 2
    after = client.get("/analytics/listening", headers=headers).json()["event_count"]
    assert after == before
