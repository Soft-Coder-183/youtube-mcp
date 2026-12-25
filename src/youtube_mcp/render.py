"""Text work only: chapters, paragraphs, timestamps and parts."""

from .errors import YouTubeError
from .models import Chapter, Segment

MAX_CHARS = 40_000
_PARAGRAPH = 600
_PARAGRAPH_WITHOUT_PUNCTUATION = 900


def clock(seconds: float) -> str:
    minutes, s = divmod(int(seconds), 60)
    h, m = divmod(minutes, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _body(segments: list[Segment], timestamps: bool) -> str:
    if timestamps:
        return "\n".join(f"[{clock(s.start)}] {s.text}" for s in segments)
    paragraphs, current = [], ""
    for segment in segments:
        current = f"{current} {segment.text}" if current else segment.text
        ended = current[-1] in ".!?…。！？"
        if len(current) >= (_PARAGRAPH if ended else _PARAGRAPH_WITHOUT_PUNCTUATION):
            paragraphs.append(current)
            current = ""
    return "\n\n".join(paragraphs + [current] if current else paragraphs)


def in_chapter(segments: list[Segment], chapters: list[Chapter], number: int) -> list[Segment]:
    """Segments of a chapter, counted from 1. Number 0 is the text before the first chapter."""
    start = chapters[number - 1].start if number else float("-inf")
    end = chapters[number].start if number < len(chapters) else float("inf")
    return [s for s in segments if start <= s.start < end]


def transcript(segments: list[Segment], chapters: list[Chapter], timestamps: bool = False) -> str:
    if not chapters:
        return _body(segments, timestamps)
    parts = []
    for number in range(len(chapters) + 1):
        body = _body(in_chapter(segments, chapters, number), timestamps)
        if body:
            parts.append(f"## {chapters[number - 1].title}\n\n{body}" if number else body)
    return "\n\n".join(parts)


def page(text: str, cursor: int = 0, limit: int = MAX_CHARS) -> tuple[str, int | None]:
    """The part of `text` that starts at `cursor`, and the cursor of the next part."""
    if cursor < 0 or (cursor and cursor >= len(text)):
        raise YouTubeError(f"cursor must be between 0 and {max(len(text) - 1, 0)}.")
    if len(text) - cursor <= limit:
        return text[cursor:], None
    window = text[cursor : cursor + limit]
    for separator in ("\n\n", "\n", ". ", " "):
        cut = window.rfind(separator)
        if cut >= limit // 2:
            end = cut + len(separator)
            return window[:end], cursor + end
    return window, cursor + limit
