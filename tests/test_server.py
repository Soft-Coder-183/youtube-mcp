import asyncio
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from youtube_mcp import captions, server, summary, youtube
from youtube_mcp.errors import RateLimited, YouTubeError
from youtube_mcp.models import Chapter, Segment, Track, Video

REAL_GET_SEGMENTS = captions.get_segments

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
    assert text("get_raw_subtitles", video="x", lang="de", format="vtt").endswith("vtt de")


def listed(letter, **more):
    return Video(id=letter * 11, title=f"Video {letter}", channel="Ada", url=youtube.watch_url(letter * 11), **more)


def test_search_videos(monkeypatch):
    monkeypatch.setattr(youtube, "search", lambda q, n, u: [listed("a", duration=65, views=1000)])
    out = text("search_videos", query="x")
    for part in ("Video a", "Ada", "1:05", "1,000", "watch?v=aaaaaaaaaaa"):
        assert part in out


def test_search_without_results(monkeypatch):
    monkeypatch.setattr(youtube, "search", lambda q, n, u: [])
    assert "No videos found" in text("search_videos", query="x")


def test_popular_says_how_many_were_considered(monkeypatch):
    monkeypatch.setattr(youtube, "channel_videos", lambda c, n, s: ([listed("a")], 200))
    assert "200" in text("get_channel_videos", channel="@x", sort="popular")


def test_search_transcript():
    out = text("search_transcript", video="x", query="SECOND")
    assert "second part" in out and "1:05" in out and "watch?v=dQw4w9WgXcQ&t=65s" in out


def test_search_transcript_without_a_match():
    assert "No match" in text("search_transcript", video="x", query="zebra")


@pytest.fixture
def three_videos(monkeypatch):
    videos = {v.id: v for v in (listed("a"), listed("b"), listed("c"))}
    monkeypatch.setattr(youtube, "channel_videos", lambda c, n, s: (list(videos.values()), 3))
    monkeypatch.setattr(youtube, "get_video", lambda value: videos[value])


def test_channel_search_reports_unread_videos(monkeypatch, three_videos):
    def segments(video, lang=None):
        if video.title == "Video b":
            raise YouTubeError("This video has no captions.")
        return Track("en", "auto", "en-orig"), [Segment(7.5, f"pricing in {video.title}")]

    monkeypatch.setattr(captions, "get_segments", segments)
    out = text("search_channel_transcripts", channel="@x", query="pricing")
    assert "pricing in Video a" in out and "pricing in Video c" in out
    assert "watch?v=aaaaaaaaaaa&t=7s" in out
    assert "Video b: This video has no captions." in out


def test_channel_search_fails_when_nothing_could_be_read(monkeypatch, three_videos):
    def segments(video, lang=None):
        raise YouTubeError("This video has no captions.")

    monkeypatch.setattr(captions, "get_segments", segments)
    with pytest.raises(ToolError, match="no captions"):
        call("search_channel_transcripts", channel="@x", query="pricing")


def test_channel_search_stops_asking_after_a_rate_limit(monkeypatch):
    videos = [listed(c) for c in "abcdefghijklmnopqrst"]
    monkeypatch.setattr(youtube, "channel_videos", lambda c, n, s: (videos, 20))
    asked = []

    def refuse(value):
        asked.append(value)
        raise RateLimited("Limited.")

    monkeypatch.setattr(youtube, "get_video", refuse)
    with pytest.raises(ToolError, match="Limited"):
        call("search_channel_transcripts", channel="@x", query="pricing", max_videos=20)
    assert len(asked) <= 4


@pytest.fixture
def playlist(monkeypatch):
    """Four videos. Tests fill `said` with the length of each transcript, or an error."""
    videos = [listed(c) for c in "abcd"]
    said = {}
    monkeypatch.setattr(youtube, "playlist_videos", lambda url, limit, start: videos[start - 1 : start - 1 + limit])
    monkeypatch.setattr(youtube, "get_video", lambda value: next(v for v in videos if v.id == value))

    def segments(video, lang=None):
        what = said[video.title[-1]]
        if isinstance(what, Exception):
            raise what
        return Track("en", "auto", "en-orig"), [Segment(0, video.title[-1].upper() * what)]

    monkeypatch.setattr(captions, "get_segments", segments)
    return said


def test_playlist_names_the_failed_video(playlist):
    playlist.update(a=50, b=YouTubeError("This video is private."), c=60)
    out = text("get_playlist_transcripts", playlist="x", limit=3)
    assert "A" * 50 in out and "C" * 60 in out and "Video b: This video is private." in out


def test_playlist_stays_within_the_budget_and_says_how_to_go_on(playlist):
    playlist.update(a=15_000, b=15_000, c=15_000, d=10)
    out = text("get_playlist_transcripts", playlist="x", limit=4)
    assert len(out) <= server.MAX_CHARS
    assert "A" * 15_000 in out and "B" * 15_000 in out and "CCC" not in out and "start=3" in out


def test_playlist_cuts_a_single_huge_video(playlist):
    playlist.update(a=90_000, b=10)
    out = text("get_playlist_transcripts", playlist="x", limit=2)
    assert len(out) <= server.MAX_CHARS and "get_transcript" in out and "start=2" in out


def test_playlist_past_its_end(playlist):
    with pytest.raises(ToolError, match="No videos"):
        call("get_playlist_transcripts", playlist="x", start=9)


def comment(author, text, likes=0, owner=False, pinned=False, replies=()):
    return {"author": author, "text": text, "likes": likes, "when": "2 years ago", "owner": owner, "pinned": pinned,
            "replies": list(replies)}  # fmt: skip


def test_comments(monkeypatch):
    monkeypatch.setattr(youtube, "comments", lambda *a, **k: [
        comment("@bob", "Great\ntalk", likes=1200)])
    out = text("get_comments", video="x")
    assert "- @bob (1,200 likes, 2 years ago): Great talk" in out


def test_replies_are_indented_and_the_owner_is_marked(monkeypatch):
    monkeypatch.setattr(youtube, "comments", lambda *a, **k: [
        comment("@bob", "Why?", pinned=True, replies=[comment("@host", "Because.", owner=True)])])
    out = text("get_comments", video="x", replies=5)
    assert "- @bob (0 likes, 2 years ago, pinned): Why?\n  - @host (0 likes, 2 years ago, channel owner): Because." in out


def test_comment_options_are_passed_on(monkeypatch):
    seen = []
    monkeypatch.setattr(youtube, "comments", lambda *a: seen.append(a) or [])
    text("get_comments", video="x", limit=7, sort="newest", replies=3)
    out = text("get_comments", video="x", owner_only=True)
    assert [a[1:] for a in seen] == [(7, "newest", 3, False), (20, "top", 0, True)]
    assert "channel owner" in out and "first 50" in out


def test_most_liked_says_how_far_it_looked(monkeypatch):
    monkeypatch.setattr(youtube, "comments", lambda *a, **k: [comment("@bob", "Hi")])
    assert "first 50 " in text("get_comments", video="x", sort="likes")
    assert "first 80 " in text("get_comments", video="x", sort="likes", limit=80)
    assert "most liked" not in text("get_comments", video="x")


def test_no_comments(monkeypatch):
    monkeypatch.setattr(youtube, "comments", lambda *a, **k: [])
    assert "No comments" in text("get_comments", video="x")


def test_frame_is_an_image(monkeypatch):
    monkeypatch.setattr(youtube, "frame", lambda video, seconds, width: b"\xff\xd8picture")
    content = call("get_video_frame", video="x", time="1:05").content[0]
    assert content.type == "image" and content.mime_type == "image/jpeg"


def test_summary_tool(monkeypatch):
    monkeypatch.setattr(summary, "watch", lambda video, focus, language: f"about {focus} in {language}")
    out = text("get_summary", video="x", focus="slides", language="Turkish")
    assert "My talk" in out and out.endswith("about slides in Turkish")


def tool_names():
    async def run():
        async with Client(server.mcp) as client:
            return {t.name: t.description for t in await client.list_tools()}

    return asyncio.run(run())


def test_all_tools_are_there_and_described():
    tools = tool_names()
    assert set(tools) == {
        "get_transcript", "get_summary", "search_transcript", "get_playlist_transcripts",
        "search_videos", "search_channel_transcripts", "get_channel_videos", "get_channel_info",
        "get_video_info", "get_video_chapters", "get_comments", "get_video_frame",
        "get_available_subtitles", "get_raw_subtitles",
    }  # fmt: skip
    assert all(tools.values())


def test_instructions_explain_both_ways_to_summarize():
    assert "youtube-summarizer" in server.mcp.instructions and "get_summary" in server.mcp.instructions


def test_summarizer_agent_uses_only_tools_that_exist():
    agent = Path(__file__).parents[1].joinpath("agents", "youtube-summarizer.md").read_text("utf8")
    allowed = re.search(r"^tools: (.+)$", agent, re.M)[1].split(", ")
    assert allowed and {t.removeprefix("mcp__youtube__") for t in allowed} <= set(tool_names())
    assert all(t.startswith("mcp__youtube__") for t in allowed)


def test_start_does_not_load_the_slow_libraries():
    """Agents give a server limited time to start. These two cost about 3 s and are only needed by tool calls."""
    code = "import sys, youtube_mcp.server; print([m for m in ('yt_dlp', 'google.genai') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"


@pytest.fixture(autouse=True)
def empty_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(captions, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(captions, "HOLD", captions.RateLimitHold())
    monkeypatch.setattr(youtube, "_videos", {})


def test_unexpected_error_in_one_video_does_not_lose_the_others(monkeypatch, three_videos):
    def segments(video, lang=None):
        if video.title == "Video b":
            raise OSError("disk trouble")
        return Track("en", "auto", "en-orig"), [Segment(0, "pricing")]

    monkeypatch.setattr(captions, "get_segments", segments)
    out = text("search_channel_transcripts", channel="@x", query="pricing")
    assert "Read 2 of the 3" in out and "Video b" in out.split("Not read:")[1]


def test_cached_videos_are_read_during_a_limit(monkeypatch):
    videos = [listed(c, auto_langs=["en-orig"]) for c in "abcdefghij"]
    monkeypatch.setattr(youtube, "channel_videos", lambda c, n, s: (videos, 10))
    monkeypatch.setattr(youtube, "get_video", lambda value: next(v for v in videos if v.id == value))
    monkeypatch.setattr(captions, "get_segments", REAL_GET_SEGMENTS)
    monkeypatch.setattr(captions, "_fetch", lambda *a: '{"events": [{"segs": [{"utf8": "pricing"}]}]}')
    for v in videos[1:]:
        REAL_GET_SEGMENTS(v)

    def refuse(*a):
        raise RateLimited("Limited.")

    monkeypatch.setattr(captions, "_fetch", refuse)
    out = text("search_channel_transcripts", channel="@x", query="pricing")
    assert "Read 9 of the 10" in out


def test_search_results_stay_within_the_limit(monkeypatch, three_videos):
    long = [Segment(i, "pricing " + "x" * 2000) for i in range(300)]
    monkeypatch.setattr(captions, "get_segments", lambda *a, **k: (Track("en", "manual", "en"), long))
    one = text("search_transcript", video="a" * 11, query="pricing")
    assert len(one) <= server.MAX_CHARS and "more matches" in one
    assert len(text("search_channel_transcripts", channel="@x", query="pricing")) <= server.MAX_CHARS


def test_comments_that_do_not_fit_are_counted(monkeypatch):
    many = [comment(f"@u{i}", "x" * 900) for i in range(100)]
    monkeypatch.setattr(youtube, "comments", lambda *a, **k: many)
    out = text("get_comments", video="x", limit=100)
    shown = out.count("- @u")
    assert len(out) <= server.MAX_CHARS and f"{100 - shown} more comments" in out
    assert out.count("x" * 900) == shown


def test_raw_subtitles_name_the_track(monkeypatch):
    monkeypatch.setattr(captions, "download", lambda video, track, fmt: "content")
    assert text("get_raw_subtitles", video="x", lang="de") == "Track: de (manual)\n\ncontent"
