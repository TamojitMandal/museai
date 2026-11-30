from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AudioFeature, ListeningEvent, Song, UserPreference, UserSongScore

MOODS = {
    "energetic": {"energy": 0.85, "tempo": 0.75, "valence": 0.75, "acousticness": 0.15},
    "relaxed": {"energy": 0.25, "tempo": 0.30, "valence": 0.55, "acousticness": 0.75},
    "focus": {"energy": 0.40, "tempo": 0.45, "valence": 0.50, "acousticness": 0.70},
    "romantic": {"energy": 0.35, "tempo": 0.35, "valence": 0.65, "acousticness": 0.65},
}
EVENT_WEIGHTS = {
    "like": 3.0,
    "save": 2.0,
    "completed": 2.0,
    "replay": 2.0,
    "skip": -2.0,
    "dislike": -3.0,
}


def normalize(value: float, values: list[float]) -> float:
    low, high = min(values, default=0.0), max(values, default=1.0)
    return (value - low) / (high - low) if high > low else 0.5


def normalized_feature(feature: AudioFeature | None, key: str, ranges: dict[str, list[float]]) -> float | None:
    if not feature:
        return None
    extractor_version = getattr(feature, "extractor_version", "")
    if extractor_version.startswith("essentia") and key in ("valence", "acousticness", "danceability"):
        return None
    value = getattr(feature, key, None)
    if value is None:
        return None
    bounds = ranges.get(key, [float(value)])
    return normalize(float(value), bounds)


def update_score(db: Session, user_id: int, song_id: int, event_type: str) -> None:
    weight = EVENT_WEIGHTS.get(event_type)
    if weight is None:
        return
    row = db.scalar(select(UserSongScore).where(UserSongScore.user_id == user_id, UserSongScore.song_id == song_id))
    if row:
        row.score = max(-10.0, min(10.0, row.score + weight))
    else:
        db.add(UserSongScore(user_id=user_id, song_id=song_id, score=weight))
    db.commit()


def rank_songs(db: Session, user_id: int | None, limit: int = 10, mood: str | None = None, language: str | None = None) -> list[dict]:
    songs = list(db.scalars(select(Song).where(Song.enabled == True)))
    if not songs:
        return []

    feature_keys = ("tempo", "energy", "valence", "acousticness", "danceability", "spectral_centroid")
    feature_ranges = {
        key: [
            float(value)
            for song in songs
            if song.features
            and not (song.features.extractor_version.startswith("essentia") and key in ("valence", "acousticness", "danceability"))
            and (value := getattr(song.features, key, None)) is not None
        ]
        for key in feature_keys
    }

    pref = db.scalar(select(UserPreference).where(UserPreference.user_id == user_id)) if user_id else None
    mood_profile = MOODS.get(mood)
    score_rows = db.scalars(select(UserSongScore).where(UserSongScore.user_id == user_id)) if user_id else []
    user_scores = {row.song_id: row.score for row in score_rows}

    preferred_genres = set(pref.favorite_genres or []) if pref else set()
    preferred_languages = set(pref.preferred_languages or []) if pref else set()
    liked_ids = set(pref.favorite_song_ids or []) if pref else set()
    for event in db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == user_id)) if user_id else []:
        if event.event_type in ("like", "save", "completed", "replay"):
            liked_ids.add(event.song_id)
    liked_songs = [db.get(Song, sid) for sid in liked_ids if db.get(Song, sid)]

    ranked = []
    for song in songs:
        features = song.features
        content = 0.0
        reasons = []
        if features:
            if liked_songs:
                similarities = []
                for liked_song in liked_songs:
                    if not liked_song.features:
                        continue
                    distances = [
                        abs(left - right)
                        for key in feature_keys
                        if (left := normalized_feature(features, key, feature_ranges)) is not None
                        and (right := normalized_feature(liked_song.features, key, feature_ranges)) is not None
                    ]
                    if distances:
                        similarities.append(1.0 - sum(distances) / len(distances))
                content = max(similarities, default=0.0)
                reasons.append("Similar to tracks you liked")

            if mood_profile:
                mood_distances = [
                    abs(value - mood_profile[key])
                    for key in mood_profile
                    if (value := normalized_feature(features, key, feature_ranges)) is not None
                ]
                mood_score = max(0.0, 1.0 - sum(mood_distances) / len(mood_distances)) if mood_distances else 0.0
            else:
                mood_score = 0.0
        else:
            mood_score = 0.0

        collaborative = normalize(user_scores.get(song.id, 0.0), list(user_scores.values())) if user_scores else 0.5
        genre_score = 1.0 if song.genre in preferred_genres else 0.0
        language_score = 1.0 if song.language in preferred_languages else 0.0
        mood_bonus = mood_score if mood_profile else 0.0

        if collaborative > 0.6:
            reasons.append("Matches your listening patterns")
        if genre_score:
            reasons.append(f"Fits your {song.genre} taste")
        if language_score:
            reasons.append(f"In your preferred {song.language} language")
        if mood_profile and mood_score >= 0.65:
            reasons.append(f"Suitable for a {mood} mood")

        score = 0.6 * content + 0.4 * collaborative + 0.12 * genre_score + 0.08 * language_score + 0.18 * mood_bonus
        if language and song.language.lower() != language.lower():
            continue
        if not reasons:
            reasons.append("A popular option to broaden your taste")
        ranked.append((score, song, list(dict.fromkeys(reasons))[:2]))

    ranked.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "song": {
                "id": song.id,
                "title": song.title,
                "artist": song.artist,
                "duration_ms": song.duration_ms,
                "language": song.language,
                "genre": song.genre,
                "album": song.album,
                "cover_url": song.cover_url,
                "playback_url": (
                    f"/songs/{song.id}/audio" if song.playback_url.startswith("local:") else song.playback_url
                ),
                "rights_status": song.rights_status,
                "audio_features": (
                    {
                        "tempo_bpm": round(song.features.tempo, 1),
                        "rms_energy": round(song.features.energy, 4),
                        "spectral_centroid_hz": round(song.features.spectral_centroid or 0.0, 1),
                    }
                    if song.features and song.features.extractor_version.startswith("essentia")
                    else None
                ),
            },
            "score": round(score, 4),
            "explanation": reasons,
        }
        for score, song, reasons in ranked[:limit]
    ]
