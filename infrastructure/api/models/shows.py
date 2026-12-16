from typing import Optional
from pydantic import BaseModel, Field

# Ratings are stars, 1–5 (domains/shows/store.py halved the old 1–10 scores once).


class ShowIn(BaseModel):
    title: str
    date_started: Optional[str] = Field(default=None, description="YYYY-MM-DD — first day, when it took more than one")
    date_watched: Optional[str] = Field(default=None, description="YYYY-MM-DD — the day you finished it")
    type: Optional[str] = None          # "movie" | "show" | "documentary"
    genre: Optional[str] = None
    platform: Optional[str] = None      # Netflix, Cinema, HBO, etc.
    companions: Optional[str] = None    # contact names, ", "-joined (as restaurants)
    rating_mf: Optional[int] = Field(default=None, ge=1, le=5)
    rating_ad: Optional[int] = Field(default=None, ge=1, le=5)
    notes: Optional[str] = None


class ShowPatch(BaseModel):
    title: Optional[str] = None
    date_started: Optional[str] = None
    date_watched: Optional[str] = None
    type: Optional[str] = None
    genre: Optional[str] = None
    platform: Optional[str] = None
    companions: Optional[str] = None
    rating_mf: Optional[int] = Field(default=None, ge=1, le=5)
    rating_ad: Optional[int] = Field(default=None, ge=1, le=5)
    notes: Optional[str] = None
    cover_url: Optional[str] = None


class ShowOut(BaseModel):
    id: int
    title: str
    date_started: Optional[str]
    date_watched: Optional[str]
    type: Optional[str]
    genre: Optional[str]
    platform: Optional[str]
    companions: Optional[str]
    rating_mf: Optional[int]
    rating_ad: Optional[int]
    notes: Optional[str]
    cover_url: Optional[str]
    created_at: str
    updated_at: str


class ShowStats(BaseModel):
    total: int
    by_year: dict
    by_type: dict
    by_genre: dict
    by_platform: dict
    avg_rating_mf: float | None
    top_rated: list
