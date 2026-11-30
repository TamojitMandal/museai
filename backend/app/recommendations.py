from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ListeningEvent, Song, UserPreference, UserSongScore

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

    ranked = []
    for song in songs:
        features = song.features
        content = 0.0
        reasons = []
        if features:
            liked_songs = [db.get(Song, sid) for sid in liked_ids if db.get(Song, sid)]
            if liked_songs:
                content = max(
                    1.0 - sum(abs(getattr(features, key) - getattr(s.features, key)) for key in ("energy", "valence", "acousticness", "danceability") if s.features) / 4
                    for s in liked_songs
                )
                reasons.append("Similar to tracks you liked")

            if mood_profile:
                mood_distance = sum(abs(getattr(features, key) - mood_profile[key]) for key in mood_profile) / len(mood_profile)
                mood_score = max(0.0, 1.0 - mood_distance)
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
                "playback_url": song.playback_url,
                "rights_status": song.rights_status,
            },
            "score": round(score, 4),
            "explanation": reasons,
        }
        for score, song, reasons in ranked[:limit]
    ]
