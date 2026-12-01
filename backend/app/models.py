from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(20), default="active")

    preferences: Mapped["UserPreference | None"] = relationship(back_populates="user", cascade="all, delete-orphan")
    scores: Mapped[list["UserSongScore"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    events: Mapped[list["ListeningEvent"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Artist(Base):
    __tablename__ = "artists"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True)


class Song(Base):
    __tablename__ = "songs"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255), index=True)
    artist: Mapped[str] = mapped_column(String(255), index=True)
    duration_ms: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(50), index=True)
    genre: Mapped[str] = mapped_column(String(100), index=True)
    album: Mapped[str] = mapped_column(String(255), default="")
    cover_url: Mapped[str] = mapped_column(String(500), default="")
    playback_url: Mapped[str] = mapped_column(String(500), default="")
    rights_status: Mapped[str] = mapped_column(String(30), default="demo")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    features: Mapped["AudioFeature | None"] = relationship(back_populates="song", cascade="all, delete-orphan", uselist=False)


class AudioFeature(Base):
    __tablename__ = "audio_features"
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True)
    tempo: Mapped[float] = mapped_column(Float)
    energy: Mapped[float] = mapped_column(Float)
    valence: Mapped[float] = mapped_column(Float)
    acousticness: Mapped[float] = mapped_column(Float)
    danceability: Mapped[float] = mapped_column(Float)
    spectral_centroid: Mapped[float | None] = mapped_column(Float, nullable=True)
    spectral_bandwidth: Mapped[float | None] = mapped_column(Float, nullable=True)
    mfcc: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    chroma: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    extractor_version: Mapped[str] = mapped_column(String(30), default="demo-v1")
    song: Mapped[Song] = relationship(back_populates="features")


class UserPreference(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    preferred_languages: Mapped[list[str] | None] = mapped_column(JSON, default=list)
    favorite_genres: Mapped[list[str] | None] = mapped_column(JSON, default=list)
    favorite_artists: Mapped[list[str] | None] = mapped_column(JSON, default=list)
    favorite_song_ids: Mapped[list[int] | None] = mapped_column(JSON, default=list)
    onboarding_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    collection_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    user: Mapped[User] = relationship(back_populates="preferences")


class ListeningEvent(Base):
    __tablename__ = "listening_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(30), index=True)
    played_ms: Mapped[int] = mapped_column(Integer, default=0)
    occurred_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, index=True)
    source: Mapped[str] = mapped_column(String(30), default="web")
    user: Mapped[User] = relationship(back_populates="events")
    song: Mapped[Song] = relationship()


class UserSongScore(Base):
    __tablename__ = "user_song_scores"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True)
    score: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    user: Mapped[User] = relationship(back_populates="scores")


class Playlist(Base):
    __tablename__ = "playlists"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    visibility: Mapped[str] = mapped_column(String(20), default="private")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class PlaylistSong(Base):
    __tablename__ = "playlist_songs"
    playlist_id: Mapped[int] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"), primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class GroupMember(Base):
    __tablename__ = "group_members"
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="member")
    joined_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
