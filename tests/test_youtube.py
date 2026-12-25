import pytest

from youtube_mcp.errors import YouTubeError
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
