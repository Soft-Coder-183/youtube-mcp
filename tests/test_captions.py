import json
from pathlib import Path

import pytest

from youtube_mcp import captions, youtube
from youtube_mcp.captions import RateLimitHold, get_segments, parse_json3, pick_track
from youtube_mcp.errors import RateLimited, YouTubeError, explain, from_yt_dlp
from youtube_mcp.models import Segment, Video


def video(manual=(), auto=(), language=None, id="x"):
    return Video(id=id, title="t", channel="c", url="u", language=language,
                 manual_langs=list(manual), auto_langs=list(auto))


@pytest.mark.parametrize("v,lang,key,kind", [
    (video(auto=["tr-orig", "tr", "en"]), None, "tr-orig", "auto"),
    (video(manual=["ar"], auto=["en-orig", "en", "ar"]), None, "en-orig", "auto"),
    (video(manual=["ar", "en"], auto=["en-orig", "en"]), None, "en", "manual"),
    (video(manual=["en-US"], auto=["en-orig"]), None, "en-US", "manual"),
    (video(auto=["en-orig", "es-orig", "en", "es"], language="es"), None, "es-orig", "auto"),
    (video(manual=["fr"]), None, "fr", "manual"),
    (video(manual=["de"], auto=["en-orig", "en", "de"]), "de", "de", "manual"),
    (video(auto=["en-orig", "en", "de"]), "en", "en-orig", "auto"),
])
def test_pick_track(v, lang, key, kind):
    t = pick_track(v, lang)
    assert (t.key, t.kind) == (key, kind)


def test_translation_is_refused_and_tracks_are_listed():
    with pytest.raises(YouTubeError, match="en"):
        pick_track(video(auto=["en-orig", "en", "de"]), "de")


def test_translated_manual_track_is_not_passed_off_as_the_original():
    with pytest.raises(YouTubeError, match="ar"):
        pick_track(video(manual=["ar"], language="en"), None)


def test_no_captions():
    with pytest.raises(YouTubeError, match="no captions"):
        pick_track(video(), None)


def test_live_chat_is_not_a_track():
    with pytest.raises(YouTubeError, match="no captions"):
        pick_track(video(manual=["live_chat"]), None)


def test_hold_doubles_and_clears():
    now = [0.0]
    h = RateLimitHold(clock=lambda: now[0])
    h.refused()
    with pytest.raises(RateLimited, match="10 min"):
        h.check()
    now[0] = 601
    h.check()
    h.refused()
    now[0] = 601 + 1199
    with pytest.raises(RateLimited):
        h.check()
    now[0] = 601 + 1201
    h.delivered(h.check())
    h.refused()
    now[0] += 601
    h.check()


def test_parallel_refusals_count_once():
    now = [0.0]
    h = RateLimitHold(clock=lambda: now[0])
    h.refused()
    h.refused()
    now[0] = 601
    h.check()


@pytest.mark.parametrize("raw,part", [
    ("Private video. Sign in", "private"),
    ("Video unavailable", "unavailable"),
    ("Sign in to confirm your age", "age"),
    ("HTTP Error 429: Too Many Requests", "limit"),
    ("Sign in to confirm you’re not a bot", "limit"),
])
def test_explain(raw, part):
    assert part in explain(raw).lower()


def test_explain_strips_yt_dlp_noise_from_unknown_messages():
    raw = "\x1b[0;31mERROR:\x1b[0m [youtube] dQw4w9WgXcQ: Something odd; please report this issue on GitHub"
    assert explain(raw) == "Something odd"


def test_only_rate_limits_become_rate_limited():
    assert isinstance(from_yt_dlp("HTTP Error 429"), RateLimited)
    assert not isinstance(from_yt_dlp("Private video"), RateLimited)


def test_parse_json3():
    data = json.loads(Path(__file__).with_name("fixtures").joinpath("sample.json3").read_text("utf8"))
    assert parse_json3(data) == [Segment(0.16, "hi everyone"), Segment(4.48, "two lines")]


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(captions, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(captions, "HOLD", RateLimitHold())


def json3(text):
    return json.dumps({"events": [{"tStartMs": 0, "segs": [{"utf8": text}]}]})


def test_cache_survives_hold(cache, monkeypatch):
    monkeypatch.setattr(captions, "_fetch", lambda *a: json3("merhaba dünya"))
    v = video(auto=["tr-orig"])
    get_segments(v)
    captions.HOLD.refused()
    monkeypatch.setattr(captions, "_fetch", lambda *a: pytest.fail("asked YouTube again"))
    track, segments = get_segments(v)
    assert track.key == "tr-orig" and segments == [Segment(0.0, "merhaba dünya")]


def test_ids_that_differ_only_in_case_do_not_share_a_cache_file(cache, monkeypatch):
    monkeypatch.setattr(captions, "_fetch", lambda v, *a: json3(v.id))
    get_segments(video(auto=["en-orig"], id="abc"))
    assert get_segments(video(auto=["en-orig"], id="ABC"))[1] == [Segment(0.0, "ABC")]


def test_refused_download_starts_the_hold(cache, monkeypatch):
    calls = []

    def refuse(*a):
        calls.append(a)
        raise RateLimited("limit")

    monkeypatch.setattr(captions, "_fetch", refuse)
    for _ in range(2):
        with pytest.raises(RateLimited):
            get_segments(video(auto=["en-orig"]))
    assert len(calls) == 1


def test_empty_track_is_an_error_and_is_not_cached(cache, monkeypatch):
    monkeypatch.setattr(captions, "_fetch", lambda *a: json3("\n"))
    with pytest.raises(YouTubeError, match="empty"):
        get_segments(video(auto=["en-orig"]))
    monkeypatch.setattr(captions, "_fetch", lambda *a: json3("ok"))
    assert get_segments(video(auto=["en-orig"]))[1]


def test_get_video_reads_metadata(monkeypatch):
    info = {
        "id": "dQw4w9WgXcQ", "title": "T", "channel": "C", "duration": 61, "view_count": 5, "upload_date": "20260315",
        "chapters": [{"title": "Intro", "start_time": 0, "end_time": 30}], "language": "en",
        "subtitles": {"en": [], "live_chat": []}, "automatic_captions": {"en-orig": []},
    }
    monkeypatch.setattr(youtube, "extract", lambda url, **k: info)
    v = youtube.get_video("https://youtu.be/dQw4w9WgXcQ")
    assert (v.title, v.upload_date, v.chapters[0].end) == ("T", "2026-03-15", 30)
    assert v.manual_langs == ["en"] and v.auto_langs == ["en-orig"]


def test_transcript_survives_a_cache_that_cannot_be_written(cache, monkeypatch):
    def locked(self, target):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(captions, "_fetch", lambda *a: json3("ok"))
    monkeypatch.setattr(Path, "replace", locked)
    assert get_segments(video(auto=["en-orig"]))[1] == [Segment(0.0, "ok")]
    assert not list(captions.CACHE_DIR.glob("*.tmp"))


def test_response_that_is_not_json_is_a_clear_error(cache, monkeypatch):
    monkeypatch.setattr(captions, "_fetch", lambda *a: "<html>sorry</html>")
    with pytest.raises(YouTubeError, match="unreadable"):
        get_segments(video(auto=["en-orig"]))


@pytest.mark.parametrize("v,lang,key", [
    (video(manual=["zh-Hans", "zh-Hant"]), "zh-TW", "zh-Hant"),
    (video(manual=["zh-Hant"], auto=["zh-Hans-orig"]), "zh-Hans", "zh-Hans-orig"),
    (video(manual=["pt-PT"], auto=["pt-BR-orig"]), "pt-BR", "pt-BR-orig"),
    (video(manual=["pt-PT"]), "pt-BR", "pt-PT"),
    (video(manual=["en-US"], auto=["en-orig"]), "en", "en-US"),
])
def test_language_variants(v, lang, key):
    assert pick_track(v, lang).key == key


def test_the_other_chinese_script_is_not_a_match():
    with pytest.raises(YouTubeError, match="zh-Hans"):
        pick_track(video(manual=["zh-Hans"]), "zh-TW")


def test_translation_from_a_manual_track_is_not_the_original():
    with pytest.raises(YouTubeError, match="de"):
        pick_track(video(manual=["de"], auto=["en-de"], language="en"), None)


def test_download_already_running_does_not_cancel_the_hold():
    h = RateLimitHold(clock=lambda: 0.0)
    early = h.check()
    h.refused()
    h.delivered(early)
    with pytest.raises(RateLimited):
        h.check()
