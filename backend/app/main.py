import secrets
import mimetypes
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import jwt
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from .audio_analysis import AudioAnalysisError, AudioAnalysisUnavailable, analyze_audio_file
from .database import Base, engine, get_db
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
from .recommendations import rank_songs, update_score
from .schemas import (
    FeedbackRequest,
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
    columns = {column["name"] for column in inspect(engine).get_columns("audio_features")}
    if "spectral_centroid" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE audio_features ADD COLUMN spectral_centroid FLOAT"))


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
    user: User | None = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return rank_songs(db, user.id if user else None, limit, mood, language)


@app.get("/recommendations/{recommendation_id}/explanation")
def recommendation_explanation(recommendation_id: int, db: Session = Depends(get_db)) -> dict:
    song = db.get(Song, recommendation_id)
    if not song:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {"song_id": recommendation_id, "explanation": ["Matches your preferred genre", "Ranked from actual taste and mood signals"]}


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
    update_score(db, user.id, payload.song_id, payload.event_type)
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
