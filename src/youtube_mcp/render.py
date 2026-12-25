"""Text work only: chapters, paragraphs, timestamps, parts and search."""

import re
from bisect import bisect_right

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


def fold(text: str) -> str:
    """Ignore case for search. All four Turkish and Latin forms of i count as the same letter."""
    return " ".join(text.replace("İ", "i").replace("I", "i").replace("ı", "i").casefold().split())


_NO_SPACES = re.compile(r"[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff]")


def find(segments: list[Segment], query: str, context: int = 2) -> list[Segment]:
    """Passages that contain the query, also when it runs over several segments. `start` is the time of the match.

    A match must begin where a word begins, so "AI" is not found in "said". It may end inside one, because Turkish and
    others put endings on words. Thai, Chinese and Japanese do not separate words, so there any place counts.
    """
    wanted = fold(query)
    if not wanted:
        raise YouTubeError("The search text is empty.")
    boundary = wanted[0].isalnum() and not _NO_SPACES.match(wanted)
    texts = [fold(s.text) for s in segments]
    starts, position = [], 0
    for text in texts:
        starts.append(position)
        position += len(text) + 1
    whole = " ".join(texts)
    hits, shown, at = [], 0, whole.find(wanted)
    while at != -1:
        first = bisect_right(starts, at) - 1
        last = bisect_right(starts, at + len(wanted) - 1) - 1
        inside_word = boundary and at > 0 and whole[at - 1].isalnum()
        if first >= shown and not inside_word:
            end = min(last + context + 1, len(segments))
            passage = segments[max(first - context, shown) : end]
            hits.append(Segment(segments[first].start, " ".join(s.text for s in passage)))
            shown = end
        at = whole.find(wanted, at + 1)
    return hits
