"""Real requests. Run with: uv run pytest -m live"""

import pytest

from youtube_mcp import captions, youtube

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
