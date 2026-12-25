import pytest

from youtube_mcp import youtube
from youtube_mcp.errors import RateLimited, YouTubeError
from youtube_mcp.models import Video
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


@pytest.mark.parametrize("value,seconds", [("4:12", 252), ("1:02:03", 3723), ("90", 90), ("1:02.5", 62.5)])
def test_parse_time(value, seconds):
    assert youtube.parse_time(value) == seconds


@pytest.mark.parametrize("value", ["abc", "", "-5", "1:2:3:4"])
def test_parse_time_rejects(value):
    with pytest.raises(YouTubeError):
        youtube.parse_time(value)


def test_frame_past_the_end_names_the_duration():
    video = Video(id="a" * 11, title="A", channel="", url="u", duration=125)
    with pytest.raises(YouTubeError, match="2:05"):
        youtube.frame(video, 126)


def test_frame_without_ffmpeg_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(youtube.shutil, "which", lambda name: None)
    with pytest.raises(YouTubeError, match="ffmpeg"):
        youtube.frame(Video(id="a" * 11, title="A", channel="", url="u", duration=125), 5)


def test_frame_takes_the_best_picture_up_to_1080p():
    formats = [
        {"url": "audio", "vcodec": "none", "height": None, "protocol": "https"},
        {"url": "4k", "vcodec": "av01", "height": 2160, "protocol": "https"},
        {"url": "hd", "vcodec": "avc1", "height": 1080, "protocol": "https"},
        {"url": "story", "vcodec": "none", "height": 90, "protocol": "mhtml"},
        {"url": "sd", "vcodec": "avc1", "height": 360, "protocol": "https"},
    ]
    assert youtube.picture_format(formats)["url"] == "hd"
    assert youtube.picture_format(formats[:2])["url"] == "4k"
    with pytest.raises(YouTubeError):
        youtube.picture_format(formats[:1])


@pytest.mark.parametrize("value", [
    "PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ",
    "https://www.youtube.com/playlist?list=PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ&index=2",
])
def test_playlist_url(value):
    assert youtube.playlist_url(value) == "https://www.youtube.com/playlist?list=PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ"


@pytest.mark.parametrize("value", ["", "https://evil.com/?list=PLAqhIrjkxbuWI23v9cThsA9GvCAUhRvKZ", "dQw4w9WgXcQ"])
def test_playlist_url_rejects(value):
    with pytest.raises(YouTubeError):
        youtube.playlist_url(value)


def test_frame_prefers_streams_that_open_quickly():
    formats = [
        {"url": "slow", "vcodec": "av01", "height": 1080, "protocol": "https"},
        {"url": "quick", "vcodec": "avc1", "height": 1080, "protocol": "m3u8_native"},
        {"url": "middle", "vcodec": "avc1", "height": 1080, "protocol": "https"},
    ]
    assert youtube.picture_format(formats)["url"] == "quick"


def test_frame_does_not_use_the_fast_client(monkeypatch):
    calls = fake_extract(monkeypatch, INFO, {"formats": []})
    monkeypatch.setattr(youtube.shutil, "which", lambda name: name)
    with pytest.raises(YouTubeError, match="no picture"):
        youtube.frame(Video(id="a" * 11, title="A", channel="", url="u", duration=125), 5)
    assert calls == ["full"]


def test_comment_limit_is_passed_as_yt_dlp_expects(monkeypatch):
    seen = {}
    monkeypatch.setattr(youtube, "extract", lambda url, **k: seen.update(k) or {"comments": []})
    youtube.comments("a" * 11, 5)
    assert seen["extractor_args"]["youtube"]["max_comments"] == ["5", "5", "0", "0"]


def raw_comment(id, likes=0, owner=False, **more):
    root = id.split(".")[0]
    return {"id": id, "parent": "root" if root == id else root, "author": f"@{id}", "text": id, "like_count": likes,
            "author_is_uploader": owner, "_time_text": "1 day ago", **more}  # fmt: skip


@pytest.fixture
def raw_comments(monkeypatch):
    seen = {}
    found = [
        raw_comment("a", 5), raw_comment("a.1"), raw_comment("a.2", owner=True), raw_comment("a.3", parent="a.2"),
        raw_comment("b", 90), raw_comment("b.1"),
        raw_comment("c", 7, owner=True, is_pinned=True),
    ]  # fmt: skip
    monkeypatch.setattr(youtube, "extract", lambda url, **k: seen.update(k["extractor_args"]["youtube"]) or {"comments": found})
    return seen


def test_replies_belong_to_their_comment(raw_comments):
    a, b, c = youtube.comments("v" * 11, 5, replies=2)
    assert [r["text"] for r in a["replies"]] == ["a.1", "a.2"] and [r["text"] for r in b["replies"]] == ["b.1"]
    assert c["owner"] and c["pinned"] and c["when"] == "1 day ago" and not a["owner"]
    assert raw_comments["max_comments"] == ["15", "5", "10", "2"]


def test_owner_only_keeps_what_the_owner_answered(raw_comments):
    a, c = youtube.comments("v" * 11, 5, owner_only=True)
    assert a["text"] == "a" and [r["text"] for r in a["replies"]] == ["a.2"]
    assert c["text"] == "c" and c["replies"] == []
    assert raw_comments["max_comments"] == ["550", "50", "500", "10"]


def test_owner_only_limit_counts_what_was_found(raw_comments):
    assert [t["text"] for t in youtube.comments("v" * 11, 1, owner_only=True)] == ["a"]


def test_comment_order(raw_comments):
    assert [t["text"] for t in youtube.comments("v" * 11, 2, "likes")] == ["b", "c"]
    assert raw_comments["comment_sort"] == ["top"] and raw_comments["max_comments"][1] == "50"
    youtube.comments("v" * 11, 80, "likes")
    assert raw_comments["max_comments"][1] == "80"
    youtube.comments("v" * 11, 2, "newest")
    assert raw_comments["comment_sort"] == ["new"] and raw_comments["max_comments"][1] == "2"
