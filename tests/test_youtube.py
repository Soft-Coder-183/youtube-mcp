import pytest

from youtube_mcp import youtube
from youtube_mcp.errors import RateLimited, YouTubeError
from youtube_mcp.youtube import channel_url, parse_video_id


@pytest.mark.parametrize("value", [
    "dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=120s",
    "https://www.youtube.com/watch?list=PL123&v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/live/dQw4w9WgXcQ?feature=share",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "youtube.com/embed/dQw4w9WgXcQ",
])
def test_parse_video_id(value):
    assert parse_video_id(value) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("value", ["", "hello", "https://vimeo.com/123", "https://evil.com/watch?v=dQw4w9WgXcQ"])
def test_parse_video_id_rejects(value):
    with pytest.raises(YouTubeError):
        parse_video_id(value)


@pytest.mark.parametrize("value,expected", [
    ("@mkbhd", "https://www.youtube.com/@mkbhd"),
    ("mkbhd", "https://www.youtube.com/@mkbhd"),
    ("https://www.youtube.com/@mkbhd/videos", "https://www.youtube.com/@mkbhd"),
    ("UCBJycsmduvYEL83R_U4JriQ", "https://www.youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ"),
    ("https://www.youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ/featured",
     "https://www.youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ"),
    ("https://www.youtube.com/c/mkbhd", "https://www.youtube.com/c/mkbhd"),
])
def test_channel_url(value, expected):
    assert channel_url(value) == expected


@pytest.mark.parametrize("value", ["", "https://evil.com/@mkbhd", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"])
def test_channel_url_rejects(value):
    with pytest.raises(YouTubeError):
        channel_url(value)


INFO = {"id": "dQw4w9WgXcQ", "title": "T", "automatic_captions": {"en-orig": []}}


def fake_extract(monkeypatch, fast, full):
    """Replace the network. `fast` and `full` are results or errors of the two client choices."""
    calls = []

    def extract(url, **opts):
        kind = "fast" if "extractor_args" in opts else "full"
        calls.append(kind)
        result = fast if kind == "fast" else full
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(youtube, "extract", extract)
    return calls


def test_fast_client_is_enough(monkeypatch):
    calls = fake_extract(monkeypatch, INFO, INFO)
    assert youtube.extract_video("u") == INFO and calls == ["fast"]


def test_full_client_is_used_when_the_fast_one_fails(monkeypatch):
    calls = fake_extract(monkeypatch, YouTubeError("unavailable"), INFO)
    assert youtube.extract_video("u") == INFO and calls == ["fast", "full"]


def test_full_client_is_used_when_the_fast_one_sees_no_captions(monkeypatch):
    fake_extract(monkeypatch, {"id": "dQw4w9WgXcQ"}, INFO)
    assert youtube.extract_video("u") == INFO


def test_rate_limit_is_not_retried_with_another_client(monkeypatch):
    calls = fake_extract(monkeypatch, RateLimited("limit"), INFO)
    with pytest.raises(RateLimited):
        youtube.extract_video("u")
    assert calls == ["fast"]
