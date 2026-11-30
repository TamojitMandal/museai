from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    display_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class OnboardingRequest(BaseModel):
    preferred_languages: list[str] = []
    favorite_genres: list[str] = []
    favorite_song_ids: list[int] = []


class FeedbackRequest(BaseModel):
    song_id: int
    event_type: Literal["like", "dislike", "save", "skip", "replay", "play", "completed"]
    played_ms: int = Field(default=0, ge=0)


class PlaybackEventRequest(BaseModel):
    song_id: int
    event_type: Literal["play", "pause", "seek", "skip", "replay", "completed"]
    played_ms: int = Field(default=0, ge=0)


class PlaylistRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    visibility: Literal["private", "public"] = "private"
    song_ids: list[int] = []


class GroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
