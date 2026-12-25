"""The MCP server: thin tools over the other modules."""

import functools
from typing import Annotated, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from . import captions, render, youtube
from .errors import YouTubeError
from .models import Track, Video
from .render import MAX_CHARS, clock

mcp = FastMCP("YouTube")

VideoArg = Annotated[str, Field(description="YouTube link of any form, or the 11 character video ID")]
LangArg = Annotated[
    str | None, Field(description="Language code such as 'en' or 'tr'. Leave empty for the language spoken in the video")
]
CursorArg = Annotated[int, Field(description="Where to continue; the previous part names the value", ge=0)]


def tool(function):
    """Register a read-only tool that answers with text and shows the reason of a failure."""

    @functools.wraps(function)
    def run(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except YouTubeError as e:
            raise ToolError(str(e)) from e

    # Without output_schema=None the text would travel twice, as content and as structured content.
    return mcp.tool(run, output_schema=None, annotations={"readOnlyHint": True, "openWorldHint": True})


def _header(video: Video, track: Track | None = None) -> str:
    facts = [
        f"Channel: {video.channel}" if video.channel else "",
        f"Duration: {clock(video.duration)}" if video.duration else "",
        f"Published: {video.upload_date}" if video.upload_date else "",
        f"Captions: {track.lang} ({track.kind})" if track else "",
    ]
    return f"# {video.title}\n\n{' | '.join(f for f in facts if f)}\n{video.url}"


def _chapter_list(video: Video) -> str:
    return "\n".join(f"{n}. {c.title} ({clock(c.start)})" for n, c in enumerate(video.chapters, 1))


def _part(text: str, cursor: int, room: int) -> str:
    """One part of a text, with a note on how to go on when there is more."""
    part, following = render.page(text, cursor, room - 200)
    if following is None:
        return part
    return (
        f"{part.rstrip()}\n\n---\n{following:,} of {len(text):,} characters shown so far. "
        f"For the next part repeat the call with cursor={following}"
    )


@tool
def get_transcript(
    video: VideoArg,
    lang: LangArg = None,
    timestamps: Annotated[bool, Field(description="Start every line with its time. Costs far more tokens")] = False,
    chapter: Annotated[int | None, Field(description="Read only this chapter, counted from 1")] = None,
    cursor: CursorArg = 0,
) -> str:
    """Read what is said in a YouTube video. Use this whenever the user gives a YouTube link.

    Returns plain text without timestamps, split by the video's chapters. Long videos come in parts.
    """
    v = youtube.get_video(video)
    chapters = v.chapters
    if chapter is not None and not 1 <= chapter <= len(chapters):
        raise YouTubeError(f"chapter must be 1 to {len(chapters)}." if chapters else "This video has no chapters.")
    track, segments = captions.get_segments(v, lang)
    header = _header(v, track)
    if chapter is not None:
        chosen = render.in_chapter(segments, chapters, chapter)
        text = render.transcript(chosen, [chapters[chapter - 1]], timestamps) or "(Nothing is said in this chapter.)"
    else:
        text = render.transcript(segments, chapters, timestamps)
        if cursor == 0 and chapters and len(text) + len(header) > MAX_CHARS - 200:
            header += f"\n\nChapters, readable one by one with chapter=N:\n{_chapter_list(v)}"
    return f"{header}\n\n{_part(text, cursor, MAX_CHARS - len(header) - 2)}"


@tool
def get_video_info(video: VideoArg) -> str:
    """Get a video's title, channel, date, views, likes, tags, caption languages and description."""
    v = youtube.get_video(video)
    facts = [
        f"Views: {v.views:,}" if v.views is not None else "",
        f"Likes: {v.likes:,}" if v.likes is not None else "",
        f"Spoken language: {captions.original_language(v) or 'unknown'}",
        f"Captions: {_track_list(v)}",
        f"Chapters: {len(v.chapters)}",
        f"Tags: {', '.join(v.tags)}" if v.tags else "",
    ]
    description = render.page(v.description or "(none)", 0, 5000)[0]
    return f"{_header(v)}\n\n" + "\n".join(f for f in facts if f) + f"\n\n## Description\n\n{description}"


@tool
def get_video_chapters(video: VideoArg) -> str:
    """List a video's chapters with their start times. Read one with get_transcript and chapter=N."""
    v = youtube.get_video(video)
    return f"{_header(v)}\n\n{_chapter_list(v) or 'This video has no chapters.'}"


def _track_list(video: Video) -> str:
    return ", ".join(f"{t.lang} ({t.kind})" for t in captions.available_tracks(video)) or "none"


@tool
def get_available_subtitles(video: VideoArg) -> str:
    """List the caption languages of a video: those written by people and the automatic one, without translations."""
    v = youtube.get_video(video)
    return f"{_header(v)}\n\nCaptions: {_track_list(v)}"


@tool
def get_raw_subtitles(
    video: VideoArg,
    lang: LangArg = None,
    format: Annotated[Literal["srt", "vtt"], Field(description="Subtitle file format")] = "srt",
    cursor: CursorArg = 0,
) -> str:
    """Get the subtitle file itself (SRT or VTT) with all its timing. To read a video, use get_transcript instead."""
    return _part(captions.get_raw(youtube.get_video(video), lang, format), cursor, MAX_CHARS)


def main() -> None:
    mcp.run(show_banner=False)
