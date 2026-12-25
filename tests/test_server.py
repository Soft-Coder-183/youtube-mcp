import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from youtube_mcp import captions, server, youtube
from youtube_mcp.errors import YouTubeError
from youtube_mcp.models import Chapter, Segment, Track, Video

VIDEO = Video(
    id="dQw4w9WgXcQ", title="My talk", channel="Ada", url="https://www.youtube.com/watch?v=dQw4w9WgXcQ", duration=125,
    views=1234567, upload_date="2026-03-15", description="About things", tags=["ai"], language="en",
    chapters=[Chapter("Intro", 0, 60), Chapter("Main", 60, 125)], manual_langs=["de"], auto_langs=["en-orig", "en", "fr"],
)
SEGMENTS = [Segment(0, "hello world."), Segment(65, "second part")]


def call(tool, **args):
    async def run():
        async with Client(server.mcp) as client:
            return await client.call_tool(tool, args)

    return asyncio.run(run())


def text(tool, **args):
    return call(tool, **args).content[0].text


@pytest.fixture(autouse=True)
def fake_youtube(monkeypatch):
    monkeypatch.setattr(youtube, "get_video", lambda value: VIDEO)
    monkeypatch.setattr(captions, "get_segments", lambda video, lang=None: (Track("en", "auto", "en-orig"), SEGMENTS))


def test_transcript_has_a_header_and_chapters():
    out = text("get_transcript", video="dQw4w9WgXcQ")
    head, body = out.split("## Intro", 1)
    for part in ("My talk", "Ada", "2:05", "en", "auto"):
        assert part in head
    assert body == "\n\nhello world.\n\n## Main\n\nsecond part"


def test_text_is_not_sent_twice():
    assert call("get_transcript", video="x").structured_content is None


def test_long_transcript_comes_in_parts_that_add_up(monkeypatch):
    segments = [Segment(i / 10, f"word{i} end.") for i in range(9000)]
    monkeypatch.setattr(captions, "get_segments", lambda *a, **k: (Track("en", "auto", "en-orig"), segments))
    out, cursor, seen = "", 0, 0
    while cursor is not None:
        part = text("get_transcript", video="x", cursor=cursor)
        assert len(part) <= server.MAX_CHARS
        if cursor == 0:
            assert "1. Intro" in part and "2. Main" in part
        cursor = int(part.rsplit("cursor=", 1)[1].split()[0].rstrip(".")) if "cursor=" in part else None
        out += part
        seen += 1
    assert seen > 1 and all(f"word{i} " in out for i in range(9000))


def test_one_chapter():
    out = text("get_transcript", video="x", chapter=2)
    assert "second part" in out and "hello" not in out


def test_chapter_out_of_range_names_the_range():
    with pytest.raises(ToolError, match="1 to 2"):
        call("get_transcript", video="x", chapter=99)


def test_youtube_errors_reach_the_agent(monkeypatch):
    def fail(value):
        raise YouTubeError("This video is private.")

    monkeypatch.setattr(youtube, "get_video", fail)
    with pytest.raises(ToolError, match="This video is private."):
        call("get_transcript", video="x")


def test_video_info():
    out = text("get_video_info", video="x")
    for part in ("My talk", "Ada", "1,234,567", "2026-03-15", "About things", "ai"):
        assert part in out


def test_video_chapters():
    assert text("get_video_chapters", video="x").endswith("1. Intro (0:00)\n2. Main (1:00)")


def test_available_subtitles_leave_out_translations():
    out = text("get_available_subtitles", video="x")
    assert "de (manual)" in out and "en (auto" in out and "fr" not in out


def test_raw_subtitles(monkeypatch):
    monkeypatch.setattr(captions, "download", lambda video, track, fmt: f"{fmt} {track.key}")
    assert text("get_raw_subtitles", video="x", lang="de", format="vtt") == "vtt de"
