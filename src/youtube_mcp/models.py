"""Plain data shared by the modules."""

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class Chapter:
    title: str
    start: float
    end: float | None = None


@dataclass
class Segment:
    start: float
    text: str


@dataclass
class Track:
    lang: str
    kind: Literal["manual", "auto"]
    key: str  # yt-dlp's language key, for example "en-orig"


@dataclass
class Video:
    id: str
    title: str
    channel: str
    url: str
    duration: float | None = None
    views: int | None = None
    likes: int | None = None
    upload_date: str | None = None
    description: str | None = None
    tags: list[str] = field(default_factory=list)
    chapters: list[Chapter] = field(default_factory=list)
    language: str | None = None
    manual_langs: list[str] = field(default_factory=list)
    auto_langs: list[str] = field(default_factory=list)
