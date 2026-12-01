import secrets
import mimetypes
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from .audio_analysis import AudioAnalysisError, AudioAnalysisUnavailable, analyze_audio_file
from .database import Base, engine, get_db
from .evaluation import evaluate_recommenders
from .models import (
    AudioFeature,
    Group,
    GroupMember,
    ListeningEvent,
    Playlist,
    PlaylistSong,
    Song,
    User,
    UserPreference,
    UserSongScore,
)
from .recommendations import (
    EVENT_WEIGHTS,
    interaction_matrix,
    interaction_matrix_from_events,
    rank_songs,
    user_preference_profile,
    user_similarities,
)
from .schemas import (
    FeedbackRequest,
    ExperimentRequest,
    GroupRequest,
    LoginRequest,
    OnboardingRequest,
    PlaybackEventRequest,
    PlaylistRequest,
    RegisterRequest,
)
from .security import create_access_token, hash_password, verify_password
from .settings import settings

app = FastAPI(title="MUSEAI API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MUSIC_LIBRARY_DIR = Path(__file__).resolve().parents[1] / "music_library"
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
SUPPORTED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}


@app.on_event("startup")
def startup() -> None:
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    MUSIC_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    db = next(get_db())
    if db.scalar(select(Song).limit(1)) is None:
        seed_catalog(db)
    else:
        update_legacy_catalog(db)
    db.close()


def migrate_schema() -> None:
    additions_by_table = {
        "audio_features": {
            "spectral_centroid": "FLOAT",
            "spectral_bandwidth": "FLOAT",
            "mfcc": "JSON",
            "chroma": "JSON",
        },
        "user_preferences": {"favorite_artists": "JSON"},
    }
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table, additions in additions_by_table.items():
            columns = {column["name"] for column in inspector.get_columns(table)}
            for name, column_type in additions.items():
                if name not in columns:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {column_type}"))


LEGACY_TRACK_TITLES = (
    "Midnight Horizons",
    "Velvet Skies",
    "Neon Rain",
    "Golden Hour",
    "Bésame Despacio",
    "Silent Current",
    "Tokyo 2 AM",
    "Dawn Assembly",
    "Monsoon Letters",
    "Pulse of Paris",
    "Deep Work",
    "Solar Bloom",
)

DEMO_TRACKS = (
    ("Ballade No. 1 in G minor, Op. 23", 240000, 98, 0.42, 0.48, 0.42, 0.36, "https://upload.wikimedia.org/wikipedia/commons/1/1b/Ballade_no._1_-_Op._23.mp3"),
    ("Ballade No. 3 in A-flat major, Op. 47", 240000, 88, 0.38, 0.58, 0.48, 0.42, "https://upload.wikimedia.org/wikipedia/commons/7/7f/Ballade_no._3_-_Op._47.mp3"),
    ("Fantaisie-Impromptu in C-sharp minor, Op. 66", 327000, 138, 0.62, 0.56, 0.36, 0.48, "https://upload.wikimedia.org/wikipedia/commons/2/2b/Fantaisie_Impromptu_Op._66.mp3"),
    ("Impromptu No. 1 in A-flat major, Op. 29", 280000, 116, 0.46, 0.62, 0.44, 0.48, "https://upload.wikimedia.org/wikipedia/commons/9/9a/Impromptu_no._1_-_Op._29.mp3"),
    ("Nocturne in B major, Op. 9 No. 3", 240000, 82, 0.28, 0.62, 0.68, 0.26, "https://upload.wikimedia.org/wikipedia/commons/a/a5/NocturneOp9No3.mp3"),
    ("Nocturne in D-flat major, Op. 27 No. 2", 240000, 76, 0.24, 0.70, 0.72, 0.24, "https://upload.wikimedia.org/wikipedia/commons/3/3f/NocturneOp27No2.mp3"),
    ("Nocturne in E-flat major, Op. 9 No. 2", 240000, 68, 0.22, 0.68, 0.74, 0.22, "https://upload.wikimedia.org/wikipedia/commons/7/7e/NocturneOp9No2.mp3"),
    ("Polonaise in C-sharp minor, Op. 26 No. 1", 240000, 112, 0.58, 0.48, 0.36, 0.46, "https://upload.wikimedia.org/wikipedia/commons/d/dd/PolonaiseOp.26No.1.mp3"),
    ("Polonaise in E-flat minor, Op. 26 No. 2", 240000, 102, 0.52, 0.44, 0.42, 0.40, "https://upload.wikimedia.org/wikipedia/commons/3/32/PolonaiseOp.26No.2.mp3"),
    ("Prelude in C major, Op. 28 No. 1", 240000, 112, 0.52, 0.64, 0.48, 0.52, "https://upload.wikimedia.org/wikipedia/commons/9/91/Prelude_Op._28_no._1.mp3"),
    ("Prelude in B major, Op. 28 No. 11", 240000, 116, 0.42, 0.62, 0.50, 0.46, "https://upload.wikimedia.org/wikipedia/commons/a/a2/Prelude_Op._28_no._11.mp3"),
    ("Prelude in G-sharp minor, Op. 28 No. 12", 240000, 96, 0.54, 0.46, 0.48, 0.44, "https://upload.wikimedia.org/wikipedia/commons/5/56/Prelude_Op._28_no._12.mp3"),
)


def seed_catalog(db: Session) -> None:
    cover_ids = [1557682250, 1493225457124, 1516280440614, 1511379938547, 1494232410401, 1487180144351, 1506157786151, 1458560871784, 1470229722913, 1511671782779, 1500530855697, 1518609878373]
    for index, (title, duration, tempo, energy, valence, acousticness, danceability, playback_url) in enumerate(DEMO_TRACKS):
        song = Song(
            title=title,
            artist="Frédéric Chopin",
            duration_ms=duration,
            language="Instrumental",
            genre="Classical",
            album="Chopin Piano Works",
            cover_url=f"https://images.unsplash.com/photo-{cover_ids[index]}?auto=format&fit=crop&w=600&q=80",
            playback_url=playback_url,
            rights_status="CC0",
        )
        db.add(song)
        db.flush()
        db.add(
            AudioFeature(
                song_id=song.id,
                tempo=tempo,
                energy=energy,
                valence=valence,
                acousticness=acousticness,
                danceability=danceability,
            )
        )
    db.commit()


def update_legacy_catalog(db: Session) -> None:
    legacy_songs = {
        song.title: song
        for song in db.scalars(select(Song).where(Song.title.in_(LEGACY_TRACK_TITLES)))
    }
    for old_title, track in zip(LEGACY_TRACK_TITLES, DEMO_TRACKS):
        song = legacy_songs.get(old_title)
        if not song:
            continue
        title, duration, tempo, energy, valence, acousticness, danceability, playback_url = track
        song.title = title
        song.artist = "Frédéric Chopin"
        song.duration_ms = duration
        song.language = "Instrumental"
        song.genre = "Classical"
        song.album = "Chopin Piano Works"
        song.playback_url = playback_url
        song.rights_status = "CC0"
        if song.features:
            song.features.tempo = tempo
            song.features.energy = energy
            song.features.valence = valence
            song.features.acousticness = acousticness
            song.features.danceability = danceability
    db.commit()


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.get(User, user_id)
    if not user or user.status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User unavailable")
    return user


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "MUSEAI"}


@app.post("/auth/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(User).where(User.email == str(payload.email).lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        display_name=payload.display_name.strip(),
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    db.add(UserPreference(user_id=user.id))
    db.commit()
    db.refresh(user)
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "user": user_public(user)}


@app.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "user": user_public(user)}


def user_public(user: User) -> dict:
    return {"id": user.id, "display_name": user.display_name, "email": user.email}


@app.get("/songs")
def songs(
    q: str | None = None,
    language: str | None = None,
    genre: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(Song).where(Song.enabled == True)
    if language:
        stmt = stmt.where(Song.language.ilike(f"%{language}%"))
    if genre:
        stmt = stmt.where(Song.genre.ilike(f"%{genre}%"))
    if q:
        stmt = stmt.where(Song.title.ilike(f"%{q}%") | Song.artist.ilike(f"%{q}%"))
    return [song_public(song) for song in db.scalars(stmt.limit(limit))]


@app.post("/songs/upload")
async def upload_song(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_AUDIO_EXTENSIONS:
        await file.close()
        raise HTTPException(status_code=415, detail="Supported formats: MP3, WAV, FLAC, OGG, M4A, and AAC")

    stored_name = f"{uuid.uuid4().hex}{extension}"
    stored_path = MUSIC_LIBRARY_DIR / stored_name
    size = 0
    saved = False
    try:
        MUSIC_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        with stored_path.open("wb") as destination:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Each audio file must be 100 MB or smaller")
                destination.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="The uploaded file is empty")

        features = analyze_audio_file(stored_path)
        song = Song(
            title=(Path(filename).stem.strip() or "Untitled track")[:255],
            artist="Local upload",
            duration_ms=int(features["duration_ms"]),
            language="Unknown",
            genre="Local",
            playback_url=f"local:{stored_name}",
            rights_status="local",
        )
        db.add(song)
        db.flush()
        db.add(
            AudioFeature(
                song_id=song.id,
                tempo=float(features["tempo"]),
                energy=float(features["energy"]),
                valence=0.5,
                acousticness=0.5,
                danceability=0.5,
                spectral_centroid=float(features["spectral_centroid"]),
                spectral_bandwidth=(
                    float(features["spectral_bandwidth"])
                    if features.get("spectral_bandwidth") is not None
                    else None
                ),
                mfcc=features.get("mfcc"),
                chroma=features.get("chroma"),
                extractor_version="essentia-local-v1",
            )
        )
        db.commit()
        saved = True
        db.refresh(song)
        return song_public(song)
    except AudioAnalysisUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AudioAnalysisError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
        if not saved:
            stored_path.unlink(missing_ok=True)


@app.get("/songs/{song_id}/audio")
def song_audio(song_id: int, db: Session = Depends(get_db)) -> FileResponse:
    song = db.get(Song, song_id)
    if not song or not song.playback_url.startswith("local:"):
        raise HTTPException(status_code=404, detail="Local audio file not found")

    stored_name = song.playback_url.removeprefix("local:")
    if not re.fullmatch(r"[0-9a-f]{32}\.(mp3|wav|flac|ogg|m4a|aac)", stored_name):
        raise HTTPException(status_code=404, detail="Local audio file not found")
    file_path = MUSIC_LIBRARY_DIR / stored_name
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Local audio file not found")
    return FileResponse(file_path, media_type=mimetypes.guess_type(file_path.name)[0] or "application/octet-stream")


@app.get("/songs/{song_id}")
def song_detail(song_id: int, db: Session = Depends(get_db)) -> dict:
    song = db.get(Song, song_id)
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")
    return song_public(song)


@app.put("/profile/onboarding")
def save_onboarding(payload: OnboardingRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    pref = db.scalar(select(UserPreference).where(UserPreference.user_id == user.id))
    pref.preferred_languages = payload.preferred_languages
    pref.favorite_genres = payload.favorite_genres
    pref.favorite_artists = payload.favorite_artists
    pref.favorite_song_ids = payload.favorite_song_ids
    pref.onboarding_complete = True
    db.commit()
    return {"onboarding_complete": True}


@app.get("/profile/music-taste")
def music_taste(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    events = list(db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == user.id)))
    genres = Counter(song.genre for event in events if (song := db.get(Song, event.song_id)))
    languages = Counter(song.language for event in events if (song := db.get(Song, event.song_id)))
    return {
        "total_events": len(events),
        "top_genres": [{"name": name, "count": count} for name, count in genres.most_common(5)],
        "top_languages": [{"name": name, "count": count} for name, count in languages.most_common(5)],
    }


@app.delete("/profile")
def delete_profile(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    db.delete(user)
    db.commit()
    return {"deleted": True}


@app.get("/recommendations")
def recommendations(
    limit: int = Query(default=10, ge=1, le=50),
    mood: str | None = None,
    language: str | None = None,
    content_weight: float = Query(default=0.6, ge=0.0, le=1.0),
    collaborative_weight: float = Query(default=0.4, ge=0.0, le=1.0),
    user: User | None = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    if content_weight + collaborative_weight == 0:
        raise HTTPException(status_code=422, detail="At least one recommendation weight must be positive")
    return rank_songs(
        db, user.id if user else None, limit, mood, language,
        content_weight, collaborative_weight,
    )


@app.get("/recommendations/individual")
def individual_recommendations(
    limit: int = Query(default=10, ge=1, le=50),
    mood: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return rank_songs(db, user.id, limit, mood, content_weight=1.0, collaborative_weight=0.0)


@app.get("/recommendations/collaborative")
def collaborative_recommendations(
    limit: int = Query(default=10, ge=1, le=50),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return rank_songs(db, user.id, limit, content_weight=0.0, collaborative_weight=1.0)


@app.get("/recommendations/item-based")
def item_based_recommendations(
    limit: int = Query(default=10, ge=1, le=50),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return rank_songs(
        db, user.id, limit, content_weight=0.0, collaborative_weight=1.0,
        collaborative_mode="item",
    )


@app.get("/analytics/listening")
def listening_analytics(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    events = list(
        db.scalars(
            select(ListeningEvent)
            .where(ListeningEvent.user_id == user.id)
            .order_by(ListeningEvent.occurred_at)
        )
    )
    played_events = [event for event in events if event.event_type in ("play", "completed", "replay")]
    positive = sum(event.event_type in ("like", "save") for event in events)
    negative = sum(event.event_type in ("dislike", "skip") for event in events)
    skips = sum(event.event_type == "skip" for event in events)
    completions = [
        min(1.0, event.played_ms / max(event.song.duration_ms, 1))
        for event in events
        if event.event_type in ("play", "pause", "completed", "replay", "skip")
        if event.song and event.played_ms > 0
    ]
    artists, genres, languages, event_types = Counter(), Counter(), Counter(), Counter()
    days, hours, songs_played = Counter(), Counter(), Counter()
    daily, weekly, monthly = Counter(), Counter(), Counter()
    for event in events:
        event_types[event.event_type] += 1
        song = event.song or db.get(Song, event.song_id)
        if song and event.event_type in ("play", "pause", "completed", "replay", "skip"):
            artists[song.artist] += 1
            genres[song.genre] += 1
            languages[song.language] += 1
        days[event.occurred_at.strftime("%a")] += 1
        hours[event.occurred_at.hour] += 1
        daily[event.occurred_at.date().isoformat()] += 1
        weekly[event.occurred_at.strftime("%G-W%V")] += 1
        monthly[event.occurred_at.strftime("%Y-%m")] += 1
        if event.event_type in ("play", "completed", "replay"):
            songs_played[event.song_id] += 1
    return {
        "total_songs_played": len(played_events),
        "total_listening_ms": sum(event.played_ms for event in events),
        "unique_songs_listened": len({event.song_id for event in played_events}),
        "likes": sum(event.event_type in ("like", "save") for event in events),
        "dislikes": sum(event.event_type == "dislike" for event in events),
        "replays": sum(event.event_type == "replay" for event in events),
        "skip_rate": round(skips / max(len(played_events), 1), 4),
        "average_completion": round(sum(completions) / len(completions), 4) if completions else None,
        "top_artists": [{"name": name, "count": count} for name, count in artists.most_common(5)],
        "top_genres": [{"name": name, "count": count} for name, count in genres.most_common(5)],
        "preferred_languages": [{"name": name, "count": count} for name, count in languages.most_common(5)],
        "activity_by_day": [{"day": day, "count": days.get(day, 0)} for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")],
        "activity_by_hour": [{"hour": hour, "count": hours.get(hour, 0)} for hour in range(24)],
        "daily_trend": [{"date": date, "count": count} for date, count in sorted(daily.items())[-30:]],
        "weekly_trend": [{"week": period, "count": count} for period, count in sorted(weekly.items())[-12:]],
        "monthly_trend": [{"month": period, "count": count} for period, count in sorted(monthly.items())[-12:]],
        "event_count": len(events),
        "engagement": {"positive": positive, "negative": negative},
        "event_type_distribution": [
            {"name": name, "count": count} for name, count in event_types.most_common(8)
        ],
    }


@app.get("/analytics/profile")
def recommendation_profile(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {
        "audio_features": user_preference_profile(db, user.id),
        "source": "database listening events and onboarding preferences",
    }


@app.get("/analytics/collaborative")
def collaborative_analytics(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    matrix, consumed = interaction_matrix(db)
    peers = user_similarities(matrix, user.id)[:10]
    own_songs = consumed.get(user.id, set())
    own_events = list(db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == user.id)))
    own_artists = {event.song.artist for event in own_events if event.song}
    own_genres = {event.song.genre for event in own_events if event.song}
    users = []
    similarity_heatmap = [{"label": "You", "values": [1.0] + [score for _, score, _ in peers]}]
    for index, (peer_id, similarity, common_count) in enumerate(peers, start=1):
        peer_events = list(db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == peer_id)))
        peer_songs = {
            song.id: song
            for event in peer_events
            if (song := event.song)
        }
        shared_artists = sorted(own_artists & {song.artist for song in peer_songs.values()})
        shared_genres = sorted(own_genres & {song.genre for song in peer_songs.values()})
        candidates = sum(
            1 for song_id, affinity in matrix.get(peer_id, {}).items()
            if affinity > 0 and song_id not in own_songs
        )
        values = [similarity]
        for other_id, _, _ in peers:
            if other_id == peer_id:
                values.append(1.0)
            else:
                values.append(next(
                    (score for candidate_id, score, _ in user_similarities(matrix, peer_id) if candidate_id == other_id),
                    0.0,
                ))
        users.append({
            "label": f"Listener {index}",
            "similarity": round(similarity, 4),
            "common_songs": common_count,
            "shared_genres": shared_genres,
            "shared_artists": shared_artists,
            "recommendation_candidates": candidates,
        })
        similarity_heatmap.append({"label": f"Listener {index}", "values": values})

    personal = rank_songs(db, user.id, limit=20)
    influence = []
    for item in personal:
        song_id = item["song"]["id"]
        contributions = []
        for index, (peer_id, similarity, _) in enumerate(peers, start=1):
            affinity = matrix.get(peer_id, {}).get(song_id, 0.0)
            if affinity > 0:
                contributions.append({
                    "neighbor": f"Listener {index}",
                    "similarity": round(similarity, 4),
                    "affinity": round(affinity, 4),
                    "collaborative_contribution": round(similarity * min(1.0, affinity / 3.0), 4),
                })
        influence.append({
            "song": item["song"],
            "score": item["score"],
            "path": ["You", "Shared listening preferences", "Similar listeners", item["song"]["title"]],
            "neighbors": contributions,
        })
    own_interactions = [
        {"song_id": song_id, "title": song.title, "affinity": round(affinity, 4)}
        for song_id, affinity in matrix.get(user.id, {}).items()
        if (song := db.get(Song, song_id))
    ]
    return {
        "similar_users": users,
        "similarity_heatmap": similarity_heatmap,
        "own_interaction_matrix": own_interactions,
        "influence": influence,
        "privacy": "Peer identities and private listening histories are not exposed.",
    }


@app.get("/analytics/evaluation")
def recommendation_evaluation(_user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    song_count = len(list(db.scalars(select(Song.id).where(Song.enabled.is_(True)))))
    real_users = list(db.scalars(select(User.id).where(~User.email.endswith(".invalid"))))
    synthetic_users = len(list(db.scalars(select(User.id).where(User.email.endswith(".invalid")))))
    real_events = list(
        db.scalars(
            select(ListeningEvent.id)
            .join(User, User.id == ListeningEvent.user_id)
            .where(
                ListeningEvent.source != "synthetic_demo",
                ~User.email.endswith(".invalid"),
            )
        )
    )
    synthetic_events = len(
        list(db.scalars(select(ListeningEvent.id).where(ListeningEvent.source == "synthetic_demo")))
    )
    active_user_count = len({
        user_id for user_id in db.scalars(
            select(ListeningEvent.user_id)
            .join(User, User.id == ListeningEvent.user_id)
            .where(
                ListeningEvent.source != "synthetic_demo",
                ~User.email.endswith(".invalid"),
            )
            .distinct()
        )
    })
    matrix, _ = interaction_matrix(db)
    observed_cells = sum(len(items) for items in matrix.values())
    possible_cells = max(1, len(real_users) * song_count)
    evaluation = evaluate_recommenders(db)
    return {
        **evaluation,
        "dataset": {
            "users": len(real_users),
            "active_users": active_user_count,
            "songs": song_count,
            "interaction_events": len(real_events),
            "matrix_sparsity": round(1 - observed_cells / possible_cells, 6),
            "synthetic_users": synthetic_users,
            "synthetic_events": synthetic_events,
        },
        "model_version": "museai-hybrid-v2",
        "last_model_update": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/experiments/simulate")
def simulate_recommendation_experiment(
    payload: ExperimentRequest,
    _user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.content_weight + payload.collaborative_weight == 0:
        raise HTTPException(status_code=422, detail="At least one model weight must be positive")
    total_weight = payload.content_weight + payload.collaborative_weight
    content_weight = payload.content_weight / total_weight
    collaborative_weight = payload.collaborative_weight / total_weight
    identifiers = [synthetic_user.id for synthetic_user in payload.users]
    if len(set(identifiers)) != len(identifiers):
        raise HTTPException(status_code=422, detail="Synthetic user IDs must be unique")
    if payload.target_user_id not in identifiers:
        raise HTTPException(status_code=422, detail="Target user must be one of the synthetic users")

    requested_song_ids = {
        song_id
        for synthetic_user in payload.users
        for song_id in (
            synthetic_user.favorite_song_ids
            + [interaction.song_id for interaction in synthetic_user.interactions]
        )
    }
    catalog = list(db.scalars(select(Song).where(Song.enabled.is_(True))))
    catalog_by_id = {song.id: song for song in catalog}
    unavailable_ids = requested_song_ids - catalog_by_id.keys()
    if unavailable_ids:
        raise HTTPException(status_code=404, detail="One or more experiment songs are unavailable")

    synthetic_user_ids = {
        synthetic_user.id: -(index + 1)
        for index, synthetic_user in enumerate(payload.users)
    }
    synthetic_events = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for synthetic_user in payload.users:
        synthetic_id = synthetic_user_ids[synthetic_user.id]
        for index, interaction in enumerate(synthetic_user.interactions):
            synthetic_events.append(SimpleNamespace(
                user_id=synthetic_id,
                song_id=interaction.song_id,
                event_type=interaction.event_type,
                played_ms=interaction.played_ms,
                occurred_at=now - timedelta(seconds=index),
            ))
    matrix, _ = interaction_matrix_from_events(synthetic_events, catalog_by_id)
    target_user = next(
        synthetic_user for synthetic_user in payload.users
        if synthetic_user.id == payload.target_user_id
    )
    target_numeric_id = synthetic_user_ids[target_user.id]
    target_events = [
        event for event in synthetic_events if event.user_id == target_numeric_id
    ]
    target_preferences = {
        "favorite_genres": target_user.favorite_genres,
        "favorite_artists": target_user.favorite_artists,
        "preferred_languages": target_user.preferred_languages,
        "favorite_song_ids": target_user.favorite_song_ids,
    }
    options = {
        "interaction_override": matrix,
        "events_override": target_events,
        "preferences_override": target_preferences,
    }
    individual = rank_songs(
        db, target_numeric_id, limit=10, content_weight=1, collaborative_weight=0,
        **options,
    )
    collaborative_results = rank_songs(
        db, target_numeric_id, limit=10, content_weight=0, collaborative_weight=1,
        **options,
    )
    item_based = rank_songs(
        db, target_numeric_id, limit=10, content_weight=0, collaborative_weight=1,
        collaborative_mode="item", **options,
    )
    hybrid = rank_songs(
        db, target_numeric_id, limit=10,
        content_weight=content_weight,
        collaborative_weight=collaborative_weight,
        **options,
    )
    names = {
        synthetic_user_ids[item.id]: item.display_name
        for item in payload.users
    }
    similarities = [
        {
            "user": names[peer_id],
            "similarity": round(score, 4),
            "common_songs": common_count,
        }
        for peer_id, score, common_count in user_similarities(matrix, target_numeric_id)
    ]
    observed_song_ids = sorted({
        song_id
        for interactions in matrix.values()
        for song_id in interactions
    })
    interaction_table = [
        {
            "user": synthetic_user.display_name,
            "interactions": [
                {
                    "song_id": song_id,
                    "title": catalog_by_id[song_id].title,
                    "affinity": round(matrix.get(synthetic_user_ids[synthetic_user.id], {}).get(song_id, 0.0), 4),
                }
                for song_id in observed_song_ids
            ],
        }
        for synthetic_user in payload.users
    ]
    return {
        "classification": "SYNTHETIC EXPERIMENT DATA — isolated from real listener events and not persisted",
        "target_user": target_user.display_name,
        "users": [
            {
                "id": synthetic_user.id,
                "display_name": synthetic_user.display_name,
                "favorite_genres": synthetic_user.favorite_genres,
                "favorite_artists": synthetic_user.favorite_artists,
                "preferred_languages": synthetic_user.preferred_languages,
                "interaction_count": len(synthetic_user.interactions),
            }
            for synthetic_user in payload.users
        ],
        "interaction_matrix": interaction_table,
        "similar_users": similarities,
        "recommendations": {
            "individual": individual,
            "user_based": collaborative_results,
            "item_based": item_based,
            "hybrid": hybrid,
        },
        "calculation": {
            "event_weights": {
                **EVENT_WEIGHTS,
                "play/pause": "2 × observed completion fraction",
            },
            "time_decay": "exp(-age_days / 90)",
            "similarity": "cosine similarity over normalized user-song interaction vectors",
            "hybrid": (
                f"{content_weight:.2f} × content + "
                f"{collaborative_weight:.2f} × user-based collaborative"
            ),
            "repetition_cap": "Three same-type events per user/song",
        },
    }


@app.get("/recommendations/{recommendation_id}/explanation")
def recommendation_explanation(
    recommendation_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    recommendation = next(
        (item for item in rank_songs(db, user.id, limit=50) if item["song"]["id"] == recommendation_id),
        None,
    )
    if not recommendation:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {
        "song_id": recommendation_id,
        "explanation": recommendation["explanation"],
        "score_breakdown": recommendation["score_breakdown"],
    }


@app.post("/mood/recommend")
def mood_recommend(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    mood = payload.get("mood")
    limit = min(max(int(payload.get("limit", 10)), 1), 50)
    return rank_songs(db, user.id, limit, mood)


@app.post("/feedback")
def feedback(payload: FeedbackRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if not db.get(Song, payload.song_id):
        raise HTTPException(status_code=404, detail="Song not found")
    db.add(ListeningEvent(user_id=user.id, song_id=payload.song_id, event_type=payload.event_type, played_ms=payload.played_ms))
    db.commit()
    return {"recorded": True}


@app.post("/playback/events")
def playback_event(payload: PlaybackEventRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if not db.get(Song, payload.song_id):
        raise HTTPException(status_code=404, detail="Song not found")
    db.add(ListeningEvent(user_id=user.id, song_id=payload.song_id, event_type=payload.event_type, played_ms=payload.played_ms))
    db.commit()
    return {"recorded": True}


@app.post("/playlists")
def create_playlist(payload: PlaylistRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    playlist = Playlist(owner_user_id=user.id, name=payload.name, visibility=payload.visibility)
    db.add(playlist)
    db.flush()
    for position, song_id in enumerate(payload.song_ids):
        if db.get(Song, song_id):
            db.add(PlaylistSong(playlist_id=playlist.id, song_id=song_id, position=position))
            db.add(ListeningEvent(
                user_id=user.id,
                song_id=song_id,
                event_type="playlist_add",
                played_ms=0,
                source="playlist",
            ))
    db.commit()
    db.refresh(playlist)
    return {"id": playlist.id, "name": playlist.name, "visibility": playlist.visibility}


DEMO_LISTENERS = (
    ("Avery", "demo-avery@example.invalid", (2, 7, 9)),
    ("Milo", "demo-milo@example.invalid", (4, 5, 6)),
    ("Noor", "demo-noor@example.invalid", (0, 1, 3)),
    ("Theo", "demo-theo@example.invalid", (8, 10, 11)),
)


def ensure_demo_listeners(db: Session) -> list[User]:
    songs = list(db.scalars(select(Song).where(Song.enabled == True).order_by(Song.id)))
    if not songs:
        raise HTTPException(status_code=503, detail="No songs are available for the demo group")

    demo_members = []
    for display_name, email, song_indexes in DEMO_LISTENERS:
        member = db.scalar(select(User).where(User.email == email))
        if not member:
            member = User(
                display_name=display_name,
                email=email,
                password_hash=hash_password(secrets.token_urlsafe(32)),
            )
            db.add(member)
            db.flush()

        favorite_songs = [songs[index] for index in song_indexes if index < len(songs)]
        favorite_ids = [song.id for song in favorite_songs]
        preference = db.get(UserPreference, member.id)
        if not preference:
            preference = UserPreference(user_id=member.id)
            db.add(preference)
        preference.favorite_genres = ["Classical"]
        preference.preferred_languages = ["Instrumental"]
        preference.favorite_song_ids = favorite_ids
        preference.onboarding_complete = True

        has_history = db.scalar(
            select(ListeningEvent.id).where(ListeningEvent.user_id == member.id).limit(1)
        )
        if not has_history:
            for position, song in enumerate(favorite_songs):
                db.add(
                    ListeningEvent(
                        user_id=member.id,
                        song_id=song.id,
                        event_type="like" if position == 0 else "completed",
                        played_ms=song.duration_ms,
                        source="synthetic_demo",
                    )
                )
                db.add(
                    UserSongScore(
                        user_id=member.id,
                        song_id=song.id,
                        score=3.0 if position == 0 else 2.0,
                    )
                )
        demo_members.append(member)

    db.flush()
    return demo_members


def group_summary(group: Group, db: Session) -> dict:
    members = []
    memberships = db.scalars(
        select(GroupMember).where(GroupMember.group_id == group.id).order_by(GroupMember.joined_at)
    )
    for membership in memberships:
        member = db.get(User, membership.user_id)
        if not member:
            continue
        preference = db.get(UserPreference, member.id)
        favorite_songs = [
            {"id": song.id, "title": song.title}
            for song_id in (preference.favorite_song_ids or [] if preference else [])
            if (song := db.get(Song, song_id))
        ]
        listening_count = len(
            list(db.scalars(select(ListeningEvent.id).where(ListeningEvent.user_id == member.id)))
        )
        members.append({
            "id": member.id,
            "display_name": member.display_name,
            "role": membership.role,
            "favorite_songs": favorite_songs,
            "listening_count": listening_count,
        })
    return {"id": group.id, "name": group.name, "members": members}


@app.get("/groups")
def list_groups(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    memberships = db.scalars(select(GroupMember).where(GroupMember.user_id == user.id))
    groups = [db.get(Group, membership.group_id) for membership in memberships]
    return [group_summary(group, db) for group in groups if group]


@app.post("/groups/demo")
def create_demo_group(
    payload: GroupRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    demo_members = ensure_demo_listeners(db)
    group = Group(name=payload.name.strip(), created_by=user.id)
    db.add(group)
    db.flush()
    db.add(GroupMember(group_id=group.id, user_id=user.id, role="owner"))
    for member in demo_members:
        db.add(GroupMember(group_id=group.id, user_id=member.id, role="member"))
    db.commit()
    db.refresh(group)
    return group_summary(group, db)


@app.post("/groups")
def create_group(payload: GroupRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    group = Group(name=payload.name, created_by=user.id)
    db.add(group)
    db.flush()
    db.add(GroupMember(group_id=group.id, user_id=user.id, role="owner"))
    db.commit()
    return {"id": group.id, "name": group.name}


@app.post("/groups/{group_id}/recommendations")
def group_recommendations(group_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    group = db.get(Group, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    member_ids = [row.user_id for row in db.scalars(select(GroupMember).where(GroupMember.group_id == group_id))]
    if user.id not in member_ids:
        raise HTTPException(status_code=403, detail="You are not a member of this group")
    member_lists = [rank_songs(db, member_id, 20) for member_id in member_ids]
    totals: dict[int, float] = {}
    for results in member_lists:
        for item in results:
            song_id = item["song"]["id"]
            totals[song_id] = totals.get(song_id, 0.0) + item["score"]
    top_ids = sorted(totals, key=lambda sid: totals[sid], reverse=True)[:10]
    by_id = {item["song"]["id"]: item for results in member_lists for item in results}
    return [by_id[sid] for sid in top_ids]


@app.get("/groups/{group_id}/recommendations")
def recommend_for_group_member(
    group_id: int,
    recipient_id: int = Query(gt=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    group = db.get(Group, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    member_ids = [row.user_id for row in db.scalars(select(GroupMember).where(GroupMember.group_id == group_id))]
    if user.id not in member_ids:
        raise HTTPException(status_code=403, detail="You are not a member of this group")
    if recipient_id not in member_ids:
        raise HTTPException(status_code=404, detail="Recipient is not a member of this group")

    recipient = db.get(User, recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")

    recipient_history = set(
        db.scalars(select(ListeningEvent.song_id).where(ListeningEvent.user_id == recipient_id))
    )
    peer_ids = [member_id for member_id in member_ids if member_id != recipient_id]
    peer_signals: dict[int, float] = {}
    peer_sources: dict[int, set[int]] = {}
    event_weights = {"like": 1.0, "save": 0.9, "completed": 0.8, "replay": 0.75, "play": 0.35}

    for peer_id in peer_ids:
        member_signals: dict[int, float] = {}
        for score in db.scalars(select(UserSongScore).where(UserSongScore.user_id == peer_id)):
            if score.score > 0:
                member_signals[score.song_id] = min(score.score / 3.0, 1.0)
        for event in db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == peer_id)):
            weight = event_weights.get(event.event_type, 0.0)
            if weight:
                member_signals[event.song_id] = max(member_signals.get(event.song_id, 0.0), weight)
        for song_id, affinity in member_signals.items():
            if song_id in recipient_history:
                continue
            peer_signals[song_id] = peer_signals.get(song_id, 0.0) + affinity
            peer_sources.setdefault(song_id, set()).add(peer_id)

    personal_scores = {
        item["song"]["id"]: item["score"]
        for item in rank_songs(db, recipient_id, 50)
    }
    candidates = []
    for song_id, affinity in peer_signals.items():
        song = db.get(Song, song_id)
        if not song or not song.enabled:
            continue
        sources = peer_sources[song_id]
        consensus = len(sources) / max(len(peer_ids), 1)
        average_affinity = affinity / len(sources)
        personal_score = max(0.0, min(personal_scores.get(song_id, 0.0), 1.0))
        score = 0.65 * consensus + 0.25 * average_affinity + 0.10 * personal_score
        candidates.append((score, song, sources))

    if not candidates:
        raise HTTPException(
            status_code=409,
            detail="There are no unlistened songs with positive group listening signals yet",
        )

    score, song, source_ids = max(candidates, key=lambda candidate: candidate[0])
    member_names = {
        member.id: member.display_name
        for member in db.scalars(select(User).where(User.id.in_(source_ids)))
    }
    return {
        "group_id": group_id,
        "recipient": {"id": recipient.id, "display_name": recipient.display_name},
        "recommendation": {
            "song": song_public(song),
            "score": round(score, 4),
            "suggested_by": [member_names[member_id] for member_id in peer_ids if member_id in source_ids],
            "explanation": ["Chosen from other group members' likes and listening history"],
        },
    }


@app.get("/discovery")
def discovery(q: str | None = None, language: str | None = None, genre: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Song).where(Song.enabled == True)
    if q:
        stmt = stmt.where(Song.title.ilike(f"%{q}%") | Song.artist.ilike(f"%{q}%"))
    if language:
        stmt = stmt.where(Song.language.ilike(f"%{language}%"))
    if genre:
        stmt = stmt.where(Song.genre.ilike(f"%{genre}%"))
    return [song_public(song) for song in db.scalars(stmt.limit(30))]


@app.get("/wrapped/weekly")
def weekly_wrapped(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    week_start = datetime.utcnow() - timedelta(days=7)
    events = list(db.scalars(select(ListeningEvent).where(ListeningEvent.user_id == user.id, ListeningEvent.occurred_at >= week_start)))
    tracks = Counter(event.song_id for event in events)
    top_tracks = []
    for song_id, count in tracks.most_common(5):
        song = db.get(Song, song_id)
        if song:
            top_tracks.append({"id": song.id, "title": song.title, "artist": song.artist, "plays": count})
    return {
        "week_start": week_start.date().isoformat(),
        "total_events": len(events),
        "minutes_listened": round(sum(event.played_ms for event in events) / 60000),
        "top_tracks": top_tracks,
    }


def song_public(song: Song) -> dict:
    local_features = None
    if song.features and song.features.extractor_version.startswith("essentia"):
        local_features = {
            "tempo_bpm": round(song.features.tempo, 1),
            "rms_energy": round(song.features.energy, 4),
            "spectral_centroid_hz": round(song.features.spectral_centroid or 0.0, 1),
        }
    return {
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
        "audio_features": local_features,
    }


# Initialize immediately for TestClient and local scripts that do not enter lifespan.
startup()
