from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import exp, sqrt
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ListeningEvent, Song, User, UserPreference

MOODS = {
    "energetic": {"energy": 0.85, "tempo": 0.75, "valence": 0.75, "acousticness": 0.15},
    "relaxed": {"energy": 0.25, "tempo": 0.30, "valence": 0.55, "acousticness": 0.75},
    "focus": {"energy": 0.40, "tempo": 0.45, "valence": 0.50, "acousticness": 0.70},
    "romantic": {"energy": 0.35, "tempo": 0.35, "valence": 0.65, "acousticness": 0.65},
}
EVENT_WEIGHTS = {
    "like": 3.0,
    "save": 2.0,
    "playlist_add": 2.0,
    "completed": 2.0,
    "replay": 2.0,
    "skip": -2.0,
    "dislike": -3.0,
}
AUDIO_FIELDS = (
    "tempo",
    "energy",
    "valence",
    "acousticness",
    "danceability",
    "spectral_centroid",
    "spectral_bandwidth",
)


class RecommendationEvent(Protocol):
    user_id: int
    song_id: int
    event_type: str
    played_ms: int
    occurred_at: datetime


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    shared = left.keys() & right.keys()
    if not shared:
        return 0.0
    dot = sum(left[key] * right[key] for key in shared)
    left_norm = sqrt(sum(value ** 2 for value in left.values()))
    right_norm = sqrt(sum(value ** 2 for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    return max(0.0, min(1.0, dot / (left_norm * right_norm)))


def _event_strength(event: RecommendationEvent, song: Song | None, now: datetime) -> float:
    weight = EVENT_WEIGHTS.get(event.event_type)
    if weight is None:
        if event.event_type not in ("play", "pause") or not song:
            return 0.0
        completion = min(1.0, max(0.0, event.played_ms / max(song.duration_ms, 1)))
        weight = 2.0 * completion
    occurred = event.occurred_at
    if occurred.tzinfo:
        occurred = occurred.astimezone(timezone.utc).replace(tzinfo=None)
    age_days = max(0.0, (now - occurred).total_seconds() / 86400)
    return weight * exp(-age_days / 90.0)


def interaction_matrix(db: Session) -> tuple[dict[int, dict[int, float]], dict[int, set[int]]]:
    """Return decayed user-song affinities, with repetition capped per user and song."""
    events = list(
        db.scalars(
            select(ListeningEvent)
            .join(User, User.id == ListeningEvent.user_id)
            .where(
                ListeningEvent.source != "synthetic_demo",
                ~User.email.endswith(".invalid"),
            )
            .order_by(ListeningEvent.occurred_at)
        )
    )
    return interaction_matrix_from_events(events, {song.id: song for song in db.scalars(select(Song))})


def interaction_matrix_from_events(
    events: list[RecommendationEvent],
    songs: dict[int, Song],
) -> tuple[dict[int, dict[int, float]], dict[int, set[int]]]:
    accumulated: dict[tuple[int, int], float] = defaultdict(float)
    consumed: dict[int, set[int]] = defaultdict(set)
    repetitions: Counter[tuple[int, int, str]] = Counter()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for event in events:
        consumed[event.user_id].add(event.song_id)
        weight = _event_strength(event, songs.get(event.song_id), now)
        if not weight:
            continue
        signature = (event.user_id, event.song_id, event.event_type)
        repetitions[signature] += 1
        if repetitions[signature] > 3:
            continue
        accumulated[(event.user_id, event.song_id)] += weight

    matrix: dict[int, dict[int, float]] = defaultdict(dict)
    for (user_id, song_id), affinity in accumulated.items():
        matrix[user_id][song_id] = max(-3.0, min(3.0, affinity))
    return dict(matrix), dict(consumed)


def user_similarities(
    matrix: dict[int, dict[int, float]], user_id: int
) -> list[tuple[int, float, int]]:
    target = matrix.get(user_id, {})
    similarities = []
    for other_id, other in matrix.items():
        if other_id == user_id:
            continue
        similarity = _cosine(target, other)
        if similarity > 0.0:
            similarities.append((other_id, similarity, len(target.keys() & other.keys())))
    return sorted(similarities, key=lambda row: row[1], reverse=True)


def _item_interaction_vectors(
    matrix: dict[int, dict[int, float]],
) -> dict[int, dict[str, float]]:
    item_vectors: dict[int, dict[str, float]] = defaultdict(dict)
    for listener_id, interactions in matrix.items():
        for song_id, affinity in interactions.items():
            item_vectors[song_id][str(listener_id)] = affinity
    return dict(item_vectors)


def _item_based_score(
    matrix: dict[int, dict[int, float]],
    user_id: int,
    candidate_song_id: int,
    item_vectors: dict[int, dict[str, float]] | None = None,
) -> float:
    target_history = matrix.get(user_id, {})
    positive_history = {
        song_id: affinity for song_id, affinity in target_history.items() if affinity > 0
    }
    if not positive_history:
        return 0.0
    if item_vectors is None:
        item_vectors = _item_interaction_vectors(matrix)
    denominator = sum(positive_history.values())
    score = sum(
        affinity * _cosine(
            item_vectors.get(candidate_song_id, {}),
            item_vectors.get(history_song_id, {}),
        )
        for history_song_id, affinity in positive_history.items()
        if history_song_id != candidate_song_id
    ) / denominator
    return max(0.0, min(1.0, score))


def _normalized_audio_vectors(songs: list[Song]) -> dict[int, dict[str, float]]:
    scalar_values: dict[str, list[float]] = defaultdict(list)
    vector_values: dict[str, list[float]] = defaultdict(list)
    for song in songs:
        feature = song.features
        if not feature:
            continue
        for field in AUDIO_FIELDS:
            value = getattr(feature, field, None)
            if value is not None and not (
                feature.extractor_version.startswith("essentia")
                and field in ("valence", "acousticness", "danceability")
            ):
                scalar_values[field].append(float(value))
        for vector_name in ("mfcc", "chroma"):
            vector = getattr(feature, vector_name, None) or []
            if isinstance(vector, list):
                for index, value in enumerate(vector):
                    if isinstance(value, (int, float)):
                        vector_values[f"{vector_name}_{index}"].append(float(value))

    normalized: dict[int, dict[str, float]] = {}
    for song in songs:
        feature = song.features
        if not feature:
            continue
        values: dict[str, float] = {}
        for field in AUDIO_FIELDS:
            raw = getattr(feature, field, None)
            samples = scalar_values[field]
            if raw is None or not samples:
                continue
            low, high = min(samples), max(samples)
            values[field] = (float(raw) - low) / (high - low) if high > low else 0.5
        for vector_name in ("mfcc", "chroma"):
            vector = getattr(feature, vector_name, None) or []
            if not isinstance(vector, list):
                continue
            for index, value in enumerate(vector):
                if isinstance(value, (int, float)):
                    key = f"{vector_name}_{index}"
                    samples = vector_values[key]
                    low, high = min(samples), max(samples)
                    values[key] = (float(value) - low) / (high - low) if high > low else 0.5
        normalized[song.id] = values
    return normalized


def _event_profiles(
    db: Session,
    user_id: int,
    songs: dict[int, Song],
    audio_vectors: dict[int, dict[str, float]],
    events_override: list[RecommendationEvent] | None = None,
    preferences_override: dict[str, list[str] | list[int]] | None = None,
) -> tuple[dict[str, float], Counter[str], Counter[str], set[int]]:
    preference = db.get(UserPreference, user_id) if preferences_override is None else None
    favorite_song_ids = (
        preferences_override.get("favorite_song_ids", [])
        if preferences_override is not None
        else (preference.favorite_song_ids or [] if preference else [])
    )
    profile: dict[str, float] = defaultdict(float)
    feature_weights: dict[str, float] = defaultdict(float)
    genre_preferences: Counter[str] = Counter()
    artist_preferences: Counter[str] = Counter()
    known_song_ids = set(favorite_song_ids)
    for song_id in known_song_ids:
        song = songs.get(song_id)
        if song:
            genre_preferences[song.genre.casefold()] += 3.0
            artist_preferences[song.artist.casefold()] += 3.0
            for key, value in audio_vectors.get(song_id, {}).items():
                profile[key] += value * 3.0
                feature_weights[key] += 3.0

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    events = (
        events_override
        if events_override is not None
        else list(db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == user_id)))
    )
    for event in events:
        song = songs.get(event.song_id)
        if not song:
            continue
        known_song_ids.add(song.id)
        strength = _event_strength(event, song, now)
        if not strength:
            continue
        genre_preferences[song.genre.casefold()] += strength
        artist_preferences[song.artist.casefold()] += strength
        for key, value in audio_vectors.get(song.id, {}).items():
            profile[key] += value * strength
            feature_weights[key] += abs(strength)

    preferred_genres = set(
        preferences_override.get("favorite_genres", [])
        if preferences_override is not None
        else (preference.favorite_genres or [] if preference else [])
    )
    for genre in preferred_genres:
        genre_preferences[genre.casefold()] += 3.0
    for artist in (
        preferences_override.get("favorite_artists", [])
        if preferences_override is not None
        else (preference.favorite_artists or [] if preference else [])
    ):
        artist_preferences[artist.casefold()] += 3.0
    for key in profile:
        profile[key] /= max(feature_weights[key], 1.0)
    return dict(profile), genre_preferences, artist_preferences, known_song_ids


def user_preference_profile(db: Session, user_id: int) -> dict[str, float]:
    songs = list(db.scalars(select(Song).where(Song.enabled.is_(True))))
    vectors = _normalized_audio_vectors(songs)
    profile, _, _, _ = _event_profiles(
        db, user_id, {song.id: song for song in songs}, vectors
    )
    return {key: round(value, 4) for key, value in profile.items()}


def rank_songs(
    db: Session,
    user_id: int | None,
    limit: int = 10,
    mood: str | None = None,
    language: str | None = None,
    content_weight: float = 0.6,
    collaborative_weight: float = 0.4,
    collaborative_mode: str = "user",
    interaction_override: dict[int, dict[int, float]] | None = None,
    events_override: list[RecommendationEvent] | None = None,
    preferences_override: dict[str, list[str] | list[int]] | None = None,
) -> list[dict]:
    songs = list(db.scalars(select(Song).where(Song.enabled.is_(True))))
    if not songs:
        return []
    songs_by_id = {song.id: song for song in songs}
    audio_vectors = _normalized_audio_vectors(songs)
    matrix = interaction_override if interaction_override is not None else interaction_matrix(db)[0]
    content_weight = max(0.0, min(1.0, content_weight))
    collaborative_weight = max(0.0, min(1.0, collaborative_weight))
    weight_total = content_weight + collaborative_weight
    if weight_total == 0:
        content_weight, collaborative_weight = 0.6, 0.4
        weight_total = 1.0
    content_weight /= weight_total
    collaborative_weight /= weight_total

    preference = db.get(UserPreference, user_id) if user_id and preferences_override is None else None
    profile, genre_preferences, artist_preferences, known_ids = (
        _event_profiles(
            db, user_id, songs_by_id, audio_vectors,
            events_override=events_override,
            preferences_override=preferences_override,
        )
        if user_id
        else ({}, Counter(), Counter(), set())
    )
    preferred_language_values = (
        preferences_override.get("preferred_languages", [])
        if preferences_override is not None
        else (preference.preferred_languages or [] if preference else [])
    )
    preferred_languages = {str(value).casefold() for value in preferred_language_values}
    mood_profile = MOODS.get(mood)
    neighbors = user_similarities(matrix, user_id)[:20] if user_id else []
    item_vectors = _item_interaction_vectors(matrix) if collaborative_mode == "item" else None
    popularity = Counter()
    for user_events in matrix.values():
        for song_id, affinity in user_events.items():
            if affinity > 0:
                popularity[song_id] += affinity
    max_popularity = max(popularity.values(), default=0.0)

    ranked = []
    for song in songs:
        if user_id and song.id in known_ids:
            continue
        if language and song.language.lower() != language.lower():
            continue
        target_vector = audio_vectors.get(song.id, {})
        audio_similarity = _cosine(profile, target_vector) if profile and target_vector else 0.0
        genre_total = sum(max(value, 0.0) for value in genre_preferences.values())
        genre_similarity = (
            max(0.0, genre_preferences.get(song.genre.casefold(), 0.0)) / genre_total
            if genre_total
            else 0.0
        )
        artist_total = sum(max(value, 0.0) for value in artist_preferences.values())
        artist_match = (
            max(0.0, artist_preferences.get(song.artist.casefold(), 0.0)) / artist_total
            if artist_total
            else 0.0
        )
        language_match = (
            1.0 if song.language.casefold() in preferred_languages else 0.0
        ) if preferred_languages else 0.5
        candidate_mood_score = 0.0
        if mood_profile and song.features:
            distances = [
                abs(target_vector[key] - expected)
                for key, expected in mood_profile.items()
                if key in target_vector
                and not (
                    song.features.extractor_version.startswith("essentia")
                    and key in ("valence", "acousticness")
                )
            ]
            candidate_mood_score = max(0.0, 1.0 - sum(distances) / len(distances)) if distances else 0.0
        content_score = (
            0.50 * audio_similarity
            + 0.22 * genre_similarity
            + 0.16 * artist_match
            + 0.12 * language_match
        )

        neighbor_total = sum(similarity for _, similarity, _ in neighbors)
        collaborative_score = 0.0
        if collaborative_mode == "item":
            collaborative_score = _item_based_score(matrix, user_id, song.id, item_vectors) if user_id else 0.0
        elif neighbor_total:
            collaborative_score = sum(
                similarity * max(0.0, min(1.0, matrix.get(neighbor_id, {}).get(song.id, 0.0) / 3.0))
                for neighbor_id, similarity, _ in neighbors
            ) / neighbor_total
        elif not profile and not genre_preferences:
            collaborative_score = popularity.get(song.id, 0.0) / max_popularity if max_popularity else 0.0

        novelty = 0.0 if song.id in known_ids else 1.0
        mood_adjustment = 0.04 * candidate_mood_score if mood_profile else 0.0
        novelty_adjustment = 0.02 * novelty
        individual_contribution = content_weight * content_score
        collaborative_contribution = collaborative_weight * collaborative_score
        hybrid_score = min(
            1.0,
            individual_contribution + collaborative_contribution + mood_adjustment + novelty_adjustment,
        )
        reasons = []
        if audio_similarity >= 0.55:
            reasons.append("Audio features align with your listening profile")
        if genre_similarity > 0:
            reasons.append(f"Matches your {song.genre} preferences")
        if artist_match > 0:
            reasons.append(f"From an artist you often enjoy")
        if language_match == 1.0:
            reasons.append(f"In your preferred {song.language} language")
        if collaborative_score >= 0.15:
            reasons.append("Recommended by listeners with similar taste")
        if mood_profile and candidate_mood_score >= 0.65:
            reasons.append(f"Fits a {mood} mood")
        if not reasons:
            reasons.append("A new discovery from the available catalog")

        ranked.append({
            "song": {
                "id": song.id,
                "title": song.title,
                "artist": song.artist,
                "duration_ms": song.duration_ms,
                "language": song.language,
                "genre": song.genre,
                "album": song.album,
                "cover_url": song.cover_url,
                "playback_url": f"/songs/{song.id}/audio" if song.playback_url.startswith("local:") else song.playback_url,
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
                "normalized_audio_profile": target_vector,
            },
            "score": hybrid_score,
            "base_score": hybrid_score,
            "content_similarity": content_score,
            "genre_similarity": genre_similarity,
            "artist_preference_match": artist_match,
            "audio_similarity": audio_similarity,
            "language_compatibility": language_match,
            "mood_compatibility": candidate_mood_score,
            "collaborative_score": collaborative_score,
            "score_breakdown": {
                "individual_score": content_score,
                "collaborative_score": collaborative_score,
                "weighted_individual": individual_contribution,
                "weighted_collaborative": collaborative_contribution,
                "mood_adjustment": mood_adjustment,
                "novelty_adjustment": novelty_adjustment,
                "diversity_adjustment": 0.0,
                "final_score": hybrid_score,
            },
            "ranking_genre": song.genre,
            "explanation": reasons[:3],
        })
    remaining = sorted(ranked, key=lambda item: item["score"], reverse=True)
    ranked = []
    selected_genres: Counter[str] = Counter()
    while remaining:
        for item in remaining:
            diversity_adjustment = -0.02 * selected_genres[item["ranking_genre"].casefold()]
            item["score_breakdown"]["diversity_adjustment"] = diversity_adjustment
            item["score_breakdown"]["final_score"] = max(
                0.0, item["base_score"] + diversity_adjustment
            )
        selected = max(
            remaining,
            key=lambda item: item["score_breakdown"]["final_score"],
        )
        selected["score"] = selected["score_breakdown"]["final_score"]
        if selected["score_breakdown"]["diversity_adjustment"]:
            selected["explanation"].append("Rank balanced to avoid repeating the same genre")
        selected_genres[selected["ranking_genre"].casefold()] += 1
        ranked.append(selected)
        remaining.remove(selected)
    for position, item in enumerate(ranked, start=1):
        item["ranking_position"] = position
        item["score"] = round(item["score"], 4)
        for key in ("content_similarity", "genre_similarity", "artist_preference_match",
                    "audio_similarity", "language_compatibility", "mood_compatibility",
                    "collaborative_score"):
            item[key] = round(item[key], 4)
        item["score_breakdown"] = {key: round(value, 4) for key, value in item["score_breakdown"].items()}
        del item["ranking_genre"]
        del item["base_score"]
    return ranked[:limit]
