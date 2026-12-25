"""Real requests. Run with: uv run pytest -m live"""

import os

import pytest

from youtube_mcp import captions, summary, youtube

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(captions, "CACHE_DIR", tmp_path)


def test_long_talk_with_chapters():
    video = youtube.get_video("zjkBMFhNj_g")
    assert len(video.chapters) == 21
    _, segments = captions.get_segments(video)
    assert sum(len(s.text) for s in segments) > 60_000


def test_turkish_video_is_read_in_turkish():
    video = youtube.get_video("WU17GTavW6Y")
    track, segments = captions.get_segments(video)
    assert track.lang == "tr" and segments


def test_search_and_date_filter():
    assert len(youtube.search("claude code", 3)) == 3
    assert youtube.search("claude code", 3, "week")


def test_popular_differs_from_newest():
    newest, _ = youtube.channel_videos("@AndrejKarpathy", 5, "date")
    popular, _ = youtube.channel_videos("@AndrejKarpathy", 5, "popular")
    assert [v.id for v in newest] != [v.id for v in popular]
    assert popular[0].views >= popular[-1].views
    assert newest[0].upload_date


def test_channel_info():
    info = youtube.channel_info("@AndrejKarpathy")
    assert info["name"] and info["subscribers"] > 100_000


def test_frame():
    assert youtube.frame(youtube.get_video("zjkBMFhNj_g"), 300, 640).startswith(b"\xff\xd8")


def test_comments():
    assert len(youtube.comments("zjkBMFhNj_g", 5)) == 5


def test_comment_replies_and_newest():
    assert any(t["replies"] for t in youtube.comments("zjkBMFhNj_g", 5, replies=2))
    assert len(youtube.comments("zjkBMFhNj_g", 5, "newest")) == 5


def test_comments_of_the_channel_owner():
    threads = youtube.comments("yVl_G-F7m8c", owner_only=True)
    assert threads and all(t["owner"] or all(r["owner"] for r in t["replies"]) for t in threads)


def test_playlist():
    videos = youtube.playlist_videos("PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ", 2, 2)
    assert [v.id for v in videos] == ["PaCmpygFfXo", "TCH_1BHY58I"]


@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs GEMINI_API_KEY")
def test_summary():
    assert len(summary.watch(youtube.get_video("WU17GTavW6Y"), language="Turkish")) > 200
