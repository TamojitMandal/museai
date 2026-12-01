from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import log2
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ListeningEvent, Song, User
from .recommendations import (
    EVENT_WEIGHTS,
    _cosine,
    _event_strength,
    _item_interaction_vectors,
    _item_based_score,
    _normalized_audio_vectors,
    user_similarities,
)

MIN_USERS = 5
MIN_EVENTS_PER_USER = 8
MODELS = ("popularity", "content", "user_based", "item_based", "hybrid")
MODEL_LABELS = {
    "popularity": "Popularity baseline",
    "content": "Content-based",
    "user_based": "User-based CF",
    "item_based": "Item-based CF",
    "hybrid": "Hybrid",
}


def _build_matrix(events: list[ListeningEvent], songs: dict[int, Song]) -> dict[int, dict[int, float]]:
    scores: dict[tuple[int, int, str], list[float]] = defaultdict(list)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for event in events:
        if event.event_type not in EVENT_WEIGHTS and event.event_type not in ("play", "pause"):
            continue
        strength = _event_strength(event, songs.get(event.song_id), now)
        if strength:
            scores[(event.user_id, event.song_id, event.event_type)].append(strength)

    totals: dict[tuple[int, int], float] = defaultdict(float)
    for (user_id, song_id, _), strengths in scores.items():
        totals[(user_id, song_id)] += sum(strengths[:3])
    matrix: dict[int, dict[int, float]] = defaultdict(dict)
    for (user_id, song_id), affinity in totals.items():
        matrix[user_id][song_id] = max(-3.0, min(3.0, affinity))
    return dict(matrix)


def _is_relevant(event: ListeningEvent, songs: dict[int, Song]) -> bool:
    if EVENT_WEIGHTS.get(event.event_type, 0) > 0:
        return True
    if event.event_type not in ("play", "pause"):
        return False
    song = songs.get(event.song_id)
    return bool(song and event.played_ms / max(song.duration_ms, 1) >= 0.8)


def _model_scores(
    model: str,
    user_id: int,
    matrix: dict[int, dict[int, float]],
    songs: list[Song],
    audio_vectors: dict[int, dict[str, float]],
    content_weight: float,
) -> list[tuple[int, float]]:
    target_history = matrix.get(user_id, {})
    seen = set(target_history)
    positive = {song_id: value for song_id, value in target_history.items() if value > 0}
    profile: dict[str, float] = defaultdict(float)
    genre_counts: Counter[str] = Counter()
    song_by_id = {song.id: song for song in songs}
    for song_id, affinity in positive.items():
        song = song_by_id.get(song_id)
        if song:
            genre_counts[song.genre] += affinity
            for key, value in audio_vectors.get(song_id, {}).items():
                profile[key] += value * affinity
    profile_total = max(sum(genre_counts.values()), 1.0)
    popularity: Counter[int] = Counter()
    for interactions in matrix.values():
        for song_id, affinity in interactions.items():
            if affinity > 0:
                popularity[song_id] += affinity
    max_popularity = max(popularity.values(), default=0.0)
    neighbors = user_similarities(matrix, user_id)[:20]
    neighbor_total = sum(similarity for _, similarity, _ in neighbors)
    item_vectors = _item_interaction_vectors(matrix) if model == "item_based" else None

    ranked = []
    for song in songs:
        if song.id in seen:
            continue
        genre_score = genre_counts.get(song.genre, 0.0) / profile_total
        audio_score = _cosine(profile, audio_vectors.get(song.id, {}))
        content_score = 0.75 * audio_score + 0.25 * genre_score
        user_score = (
            sum(
                similarity * max(0.0, matrix.get(peer_id, {}).get(song.id, 0.0) / 3.0)
                for peer_id, similarity, _ in neighbors
            ) / neighbor_total
            if neighbor_total
            else 0.0
        )
        popularity_score = popularity.get(song.id, 0.0) / max_popularity if max_popularity else 0.0
        if model == "popularity":
            score = popularity_score
        elif model == "content":
            score = content_score
        elif model == "user_based":
            score = user_score
        elif model == "item_based":
            score = _item_based_score(matrix, user_id, song.id, item_vectors)
        else:
            score = content_weight * content_score + (1.0 - content_weight) * user_score
        ranked.append((song.id, score))
    return sorted(ranked, key=lambda row: row[1], reverse=True)


def _ndcg(recommendations: list[int], relevant: set[int], k: int = 10) -> float:
    dcg = sum(1 / log2(index + 2) for index, song_id in enumerate(recommendations[:k]) if song_id in relevant)
    ideal = sum(1 / log2(index + 2) for index in range(min(len(relevant), k)))
    return dcg / ideal if ideal else 0.0


def _map_at_k(recommendations: list[int], relevant: set[int], k: int = 10) -> float:
    if not relevant:
        return 0.0
    hits = 0
    precision_sum = 0.0
    for index, song_id in enumerate(recommendations[:k], start=1):
        if song_id in relevant:
            hits += 1
            precision_sum += hits / index
    return precision_sum / min(len(relevant), k)


def _metric_summary(
    rankings: dict[int, list[int]],
    relevant_by_user: dict[int, set[int]],
    catalog: list[Song],
    training_popularity: Counter[int],
    interaction_total: int,
) -> dict:
    users = list(rankings)
    if not users:
        return {"users_evaluated": 0}
    precision = {k: [] for k in (5, 10)}
    recall = {k: [] for k in (5, 10)}
    ndcg_values, map_values, recommended_ids = [], [], set()
    diversity_values, novelty_values = [], []
    catalog_by_id = {song.id: song for song in catalog}
    smoothing_total = interaction_total + max(len(catalog), 1)
    for user_id in users:
        recommended = rankings[user_id]
        relevant = relevant_by_user[user_id]
        recommended_ids.update(recommended)
        for k in (5, 10):
            top = recommended[:k]
            hits = len(set(top) & relevant)
            precision[k].append(hits / k)
            recall[k].append(hits / len(relevant) if relevant else 0.0)
        ndcg_values.append(_ndcg(recommended, relevant))
        map_values.append(_map_at_k(recommended, relevant))
        genres = [catalog_by_id[song_id].genre for song_id in recommended if song_id in catalog_by_id]
        if len(genres) > 1:
            pairs = len(genres) * (len(genres) - 1) / 2
            same_genre_pairs = sum(
                genres[left] == genres[right]
                for left in range(len(genres))
                for right in range(left + 1, len(genres))
            )
            diversity_values.append(1.0 - same_genre_pairs / pairs)
        else:
            diversity_values.append(0.0)
        novelty_values.extend(
            -log2((training_popularity.get(song_id, 0.0) + 1.0) / smoothing_total)
            for song_id in recommended
        )

    mean = lambda values: round(sum(values) / len(values), 4) if values else 0.0
    return {
        "users_evaluated": len(users),
        "precision_at_5": mean(precision[5]),
        "precision_at_10": mean(precision[10]),
        "recall_at_5": mean(recall[5]),
        "recall_at_10": mean(recall[10]),
        "ndcg_at_10": mean(ndcg_values),
        "map_at_10": mean(map_values),
        "catalog_coverage": round(len(recommended_ids) / max(len(catalog), 1), 4),
        "recommendation_diversity": mean(diversity_values),
        "novelty": mean(novelty_values),
    }


def evaluate_recommenders(db: Session) -> dict:
    songs = list(db.scalars(select(Song).where(Song.enabled.is_(True))))
    events = list(
        db.scalars(
            select(ListeningEvent)
            .join(User, User.id == ListeningEvent.user_id)
            .where(
                ListeningEvent.source != "synthetic_demo",
                ~User.email.endswith(".invalid"),
            )
            .order_by(ListeningEvent.occurred_at, ListeningEvent.id)
        )
    )
    songs_by_id = {song.id: song for song in songs}
    grouped: dict[int, list[ListeningEvent]] = defaultdict(list)
    for event in events:
        if event.event_type in (*EVENT_WEIGHTS, "play", "pause"):
            grouped[event.user_id].append(event)
    eligible = {
        user_id: user_events
        for user_id, user_events in grouped.items()
        if len(user_events) >= MIN_EVENTS_PER_USER
    }
    if len(eligible) < MIN_USERS:
        return {
            "status": "insufficient_data",
            "message": (
                f"At least {MIN_USERS} users with {MIN_EVENTS_PER_USER} chronological events each "
                "are required for a chronological held-out train/validation/test evaluation."
            ),
            "eligible_users": len(eligible),
            "required_users": MIN_USERS,
            "required_events_per_user": MIN_EVENTS_PER_USER,
            "models": [],
            "metrics": None,
        }

    splits: dict[int, tuple[list[ListeningEvent], list[ListeningEvent], list[ListeningEvent]]] = {}
    for user_id, user_events in eligible.items():
        train_end = max(1, int(len(user_events) * 0.6))
        validation_end = max(train_end + 1, int(len(user_events) * 0.8))
        validation_end = min(validation_end, len(user_events) - 1)
        splits[user_id] = (
            user_events[:train_end],
            user_events[train_end:validation_end],
            user_events[validation_end:],
        )
    evaluable_users = sum(
        bool(
            {
                event.song_id for event in test
                if _is_relevant(event, songs_by_id)
            }
            - {event.song_id for event in train + validation}
        )
        for train, validation, test in splits.values()
    )
    if evaluable_users < MIN_USERS:
        return {
            "status": "insufficient_data",
            "message": (
                f"Only {evaluable_users} users have positive, previously unseen test interactions; "
                f"at least {MIN_USERS} are required."
            ),
            "eligible_users": len(eligible),
            "held_out_users": evaluable_users,
            "required_users": MIN_USERS,
            "required_events_per_user": MIN_EVENTS_PER_USER,
            "models": [],
            "metrics": None,
        }

    audio_vectors = _normalized_audio_vectors(songs)
    validation_scores: dict[float, list[float]] = {0.4: [], 0.6: [], 0.8: []}
    validation_matrix = _build_matrix(
        [event for rows in splits.values() for event in rows[0]],
        songs_by_id,
    )
    for user_id, (_, validation, _) in splits.items():
        validation_relevant = {
            event.song_id for event in validation
            if _is_relevant(event, songs_by_id)
        } - set(validation_matrix.get(user_id, {}))
        if not validation_relevant:
            continue
        for content_weight in validation_scores:
            predictions = [
                song_id for song_id, _ in _model_scores(
                    "hybrid", user_id, validation_matrix, songs, audio_vectors, content_weight
                )[:10]
            ]
            validation_scores[content_weight].append(_ndcg(predictions, validation_relevant))
    selected_weight = max(
        (weight for weight in validation_scores if validation_scores[weight]),
        key=lambda weight: sum(validation_scores[weight]) / len(validation_scores[weight]),
        default=0.6,
    )

    all_train_validation = [
        event
        for _, (train, validation, _) in splits.items()
        for event in train + validation
    ]
    test_matrix = _build_matrix(all_train_validation, songs_by_id)
    popularity = Counter()
    for interactions in test_matrix.values():
        for song_id, affinity in interactions.items():
            if affinity > 0:
                popularity[song_id] += affinity
    interaction_total = sum(popularity.values())
    metrics_by_model = {}
    latency_by_model = {}
    for model in MODELS:
        rankings, relevant_by_user = {}, {}
        started = perf_counter()
        for user_id, (_, _, test) in splits.items():
            relevant = {
                event.song_id for event in test
                if _is_relevant(event, songs_by_id)
                and event.song_id not in set(test_matrix.get(user_id, {}))
            }
            if not relevant:
                continue
            rankings[user_id] = [
                song_id for song_id, _ in _model_scores(
                    model, user_id, test_matrix, songs, audio_vectors, selected_weight
                )[:10]
            ]
            relevant_by_user[user_id] = relevant
        latency_by_model[model] = round(
            (perf_counter() - started) * 1000 / max(len(rankings), 1), 3
        )
        metrics_by_model[model] = _metric_summary(
            rankings, relevant_by_user, songs, popularity, interaction_total
        )

    return {
        "status": "evaluated",
        "message": "Metrics use chronological per-user 60/20/20 train/validation/test splits.",
        "eligible_users": len(eligible),
        "validation_weights": {"content": selected_weight, "collaborative": 1.0 - selected_weight},
        "metrics": metrics_by_model,
        "models": [
            {
                "name": MODEL_LABELS[model],
                **metrics_by_model[model],
                "recommendation_latency_ms": latency_by_model[model],
            }
            for model in MODELS
        ],
    }
