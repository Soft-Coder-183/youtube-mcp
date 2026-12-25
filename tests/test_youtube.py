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


def entry(letter, views=None, **more):
    return {"id": letter * 11, "title": letter.upper(), "view_count": views, **more}


def test_popular_sorts_by_views(monkeypatch):
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"entries": [entry("a", 5), entry("b", 9), entry("c")]})
    videos, considered = youtube.channel_videos("@x", 2, "popular")
    assert [v.title for v in videos] == ["B", "A"] and considered == 3


def test_channel_videos_by_date_keep_youtubes_order(monkeypatch):
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"entries": [entry("a", 5), entry("b", 9)]})
    assert [v.title for v in youtube.channel_videos("@x", 5, "date")[0]] == ["A", "B"]


def test_search_skips_channels_and_playlists(monkeypatch):
    entries = [{"id": "UCBJycsmduvYEL83R_U4JriQ", "title": "a channel"}, None, entry("a"), entry("b")]
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"entries": entries})
    assert [v.title for v in youtube.search("x", 1, "week")] == ["A"]


def test_search_address_escapes_the_query(monkeypatch):
    seen = []
    monkeypatch.setattr(youtube, "extract", lambda url, **k: seen.append(url) or {"entries": []})
    youtube.search("c# & c++", 3, "week")
    assert seen == ["https://www.youtube.com/results?search_query=c%23+%26+c%2B%2B&sp=EgIIAw%3D%3D"]


def test_list_entries_get_an_approximate_date():
    assert youtube.to_video(entry("a", timestamp=1767225600)).upload_date == "~2026-01-01"


def test_channel_info(monkeypatch):
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {
        "channel": "Ada", "channel_id": "UC1", "channel_url": "https://www.youtube.com/channel/UC1",
        "channel_follower_count": 1200, "description": "About"})
    assert youtube.channel_info("@ada") == {
        "name": "Ada", "id": "UC1", "url": "https://www.youtube.com/channel/UC1", "subscribers": 1200,
        "description": "About"}


def test_subscribers_come_from_a_video_when_the_channel_page_has_none(monkeypatch):
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"channel": "Ada", "entries": [entry("a")]})
    monkeypatch.setattr(youtube, "extract_video", lambda url: {"channel_follower_count": 1200})
    assert youtube.channel_info("@ada")["subscribers"] == 1200


def test_channel_info_survives_an_unreadable_video(monkeypatch):
    def fail(url):
        raise YouTubeError("private")

    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"channel": "Ada", "entries": [entry("a")]})
    monkeypatch.setattr(youtube, "extract_video", fail)
    assert youtube.channel_info("@ada")["subscribers"] is None


def test_channel_without_a_videos_tab_still_has_info(monkeypatch):
    def extract(url, **k):
        if url.endswith("/videos"):
            raise YouTubeError("This channel does not have a videos tab")
        return {"channel": "Ada", "channel_follower_count": 5}

    monkeypatch.setattr(youtube, "extract", extract)
    assert youtube.channel_info("@ada")["subscribers"] == 5
