"""Everything that asks YouTube for something other than captions, through yt-dlp."""

import logging
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlparse

from .errors import RateLimited, YouTubeError, from_yt_dlp
from .models import Chapter, Video
from .render import clock

_log = logging.getLogger(__name__)
_VIDEO_TTL = 3600
CommentSort = Literal["top", "newest", "likes"]
# Every comment with replies costs one more request; scans of 100 with replies soon led to a rate limit.
COMMENT_SCAN = 50
OWNER_REPLY_SCAN = 10
_videos: dict[str, tuple[float, Video]] = {}

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "www.youtube-nocookie.com"}


def _split(value: str) -> tuple[str, list[str], dict[str, list[str]]]:
    """Host, path parts and query of a link, with or without its scheme."""
    url = urlparse(value if "://" in value else f"https://{value}")
    return (url.hostname or "").lower(), [p for p in url.path.split("/") if p], parse_qs(url.query)


def parse_video_id(value: str) -> str:
    value = value.strip()
    if _VIDEO_ID.fullmatch(value):
        return value
    host, path, query = _split(value)
    candidate = ""
    if host in ("youtu.be", "www.youtu.be") and path:
        candidate = path[0]
    elif host in _HOSTS:
        if "v" in query:
            candidate = query["v"][0]
        elif len(path) >= 2 and path[0] in ("shorts", "live", "embed", "v"):
            candidate = path[1]
    if not _VIDEO_ID.fullmatch(candidate):
        raise YouTubeError(f"Not a YouTube video link or 11 character video ID: {value!r}")
    return candidate


def channel_url(value: str) -> str:
    value = value.strip()
    if _CHANNEL_ID.fullmatch(value):
        return f"https://www.youtube.com/channel/{value}"
    if re.fullmatch(r"@?[\w.·-]+", value) and not value.lower().endswith("youtube.com"):
        return f"https://www.youtube.com/@{value.lstrip('@')}"
    host, path, _ = _split(value)
    if host in _HOSTS and path:
        if path[0].startswith("@"):
            return f"https://www.youtube.com/{path[0]}"
        if path[0] in ("channel", "c", "user") and len(path) >= 2:
            return f"https://www.youtube.com/{path[0]}/{path[1]}"
    raise YouTubeError(f"Not a YouTube channel link, @handle or channel ID: {value!r}")


class _Logger:
    """Keeps yt-dlp away from stdout, which carries the MCP protocol."""

    def debug(self, message: str) -> None:
        _log.debug(message)

    info = warning = error = debug


def extract(url: str, download: bool = False, **opts) -> dict:
    """Run yt-dlp once. Every request to YouTube goes through here."""
    import yt_dlp  # slow to load, so not at server start

    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _Logger(),
        "skip_download": True,
        "noplaylist": True,
        # Only metadata is wanted, so any format will do. "all" keeps a video with odd formats readable.
        "format": "bestvideo*+bestaudio/best/all",
        **opts,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=download)
    except yt_dlp.utils.YoutubeDLError as e:
        raise from_yt_dlp(str(e)) from e
    if not info:
        raise YouTubeError("YouTube returned nothing for this address.")
    return info


def extract_video(url: str, **opts) -> dict:
    """Metadata of one video, with the quick client first.

    Measured on 2026-12-25: android_vr answers in 1.5 s and yt-dlp's default clients in 6 s, with the same captions and
    chapters. It cannot open every video, so the default clients are the fallback.
    """
    try:
        info = extract(url, extractor_args={"youtube": {"player_client": ["android_vr"]}}, **opts)
        if info.get("subtitles") or info.get("automatic_captions"):
            return info
    except RateLimited:
        raise
    except YouTubeError:
        pass
    return extract(url, **opts)


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def to_video(info: dict) -> Video:
    """Build a Video from full metadata or from a short list entry."""
    date = info.get("upload_date")
    if date:
        date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    elif info.get("timestamp"):  # lists only say "3 weeks ago"
        date = f"~{datetime.fromtimestamp(info['timestamp'], UTC):%Y-%m-%d}"
    return Video(
        id=info["id"],
        title=info.get("title") or "(no title)",
        channel=info.get("channel") or info.get("uploader") or "",
        url=watch_url(info["id"]),
        duration=info.get("duration"),
        views=info.get("view_count"),
        likes=info.get("like_count"),
        upload_date=date,
        description=info.get("description"),
        tags=info.get("tags") or [],
        chapters=[
            Chapter(c.get("title") or "(untitled)", c.get("start_time") or 0, c.get("end_time"))
            for c in info.get("chapters") or []
        ],
        language=info.get("language"),
        manual_langs=[k for k in info.get("subtitles") or {} if k != "live_chat"],
        auto_langs=list(info.get("automatic_captions") or {}),
    )


def known_video(video_id: str) -> Video | None:
    """A video whose metadata was read recently, without asking YouTube."""
    cached = _videos.get(video_id)
    return cached[1] if cached and time.monotonic() - cached[0] < _VIDEO_TTL else None


def get_video(value: str) -> Video:
    video_id = parse_video_id(value)
    if known := known_video(video_id):
        return known
    video = to_video(extract_video(watch_url(video_id)))
    _videos[video_id] = (time.monotonic(), video)
    return video


Uploaded = Literal["hour", "today", "week", "month", "year"]
_UPLOADED = {"hour": "EgIIAQ==", "today": "EgIIAg==", "week": "EgIIAw==", "month": "EgIIBA==", "year": "EgIIBQ=="}
_POPULAR_POOL = 200


def _list(url: str, limit: int, start: int = 1) -> list[Video]:
    """Videos of any list page, without opening each one."""
    info = extract(
        url,
        noplaylist=False,
        extract_flat=True,
        playlist_items=f"{start}:{start + limit - 1}",
        extractor_args={"youtubetab": {"approximate_date": [""]}},
    )
    return [to_video(e) for e in info.get("entries") or [] if e and _VIDEO_ID.fullmatch(e.get("id") or "")]


def search(query: str, limit: int = 10, uploaded: Uploaded | None = None) -> list[Video]:
    if not uploaded:
        return _list(f"ytsearch{limit}:{query}", limit)
    params = urlencode({"search_query": query, "sp": _UPLOADED[uploaded]})
    # The results page mixes in channels and playlists, so read more than needed.
    return _list(f"https://www.youtube.com/results?{params}", limit * 2)[:limit]


def channel_videos(channel: str, limit: int = 20, sort: Literal["date", "popular"] = "date") -> tuple[list[Video], int]:
    """Videos of a channel, and how many were considered.

    YouTube ignores the old address for sorting by popularity, so the sorting happens here over the recent videos.
    """
    videos = _list(f"{channel_url(channel)}/videos", _POPULAR_POOL if sort == "popular" else limit)
    considered = len(videos)
    if sort == "popular":
        videos.sort(key=lambda v: v.views or 0, reverse=True)
    return videos[:limit], considered


def channel_info(channel: str) -> dict:
    url = channel_url(channel)
    options = {"noplaylist": False, "extract_flat": True, "playlistend": 1}
    try:
        info = extract(f"{url}/videos", **options)
    except RateLimited:
        raise
    except YouTubeError:  # a channel with only shorts or streams has no videos tab
        info = extract(url, **options)
    subscribers = info.get("channel_follower_count")
    if subscribers is None:  # yt-dlp no longer finds it on channel pages (2026-12-25), video pages still have it
        for entry in info.get("entries") or []:
            if _VIDEO_ID.fullmatch(entry.get("id") or ""):
                try:
                    subscribers = extract_video(watch_url(entry["id"])).get("channel_follower_count")
                except YouTubeError:
                    pass
                break
    return {
        "name": info.get("channel") or info.get("title") or "",
        "id": info.get("channel_id"),
        "url": info.get("channel_url") or url,
        "subscribers": subscribers,
        "description": (info.get("description") or "").strip(),
    }


def playlist_url(value: str) -> str:
    value = value.strip()
    list_id = value
    if not re.fullmatch(r"(PL|UU|OL|FL)[\w-]{10,}", value):
        host, _, query = _split(value)
        list_id = query.get("list", [""])[0] if host in _HOSTS or host == "youtu.be" else ""
    if not re.fullmatch(r"[\w-]{10,}", list_id):
        raise YouTubeError(f"Not a YouTube playlist link or playlist ID: {value!r}")
    return f"https://www.youtube.com/playlist?list={list_id}"


def playlist_videos(playlist: str, limit: int = 10, start: int = 1) -> list[Video]:
    return _list(playlist_url(playlist), limit, start)


def comments(
    video_id: str, limit: int = 20, sort: CommentSort = "top", replies: int = 0, owner_only: bool = False
) -> list[dict]:
    """Top-level comments, each with up to that many `replies`.

    owner_only keeps what the channel owner wrote, and the comments they answered. YouTube has no such filter and no
    order by likes, so both look through the first COMMENT_SCAN comments, or more if the limit is higher for likes.
    """
    scan = COMMENT_SCAN if owner_only else max(limit, COMMENT_SCAN) if sort == "likes" else limit
    per_comment = OWNER_REPLY_SCAN if owner_only else replies
    # In all, top-level, replies, replies per comment. One string "5,5,0,0" is silently read as no limit.
    numbers = [scan * (1 + per_comment), scan, scan * per_comment, per_comment]
    asked = {"max_comments": [str(n) for n in numbers], "comment_sort": ["new" if sort == "newest" else "top"]}
    try:
        info = extract(
            watch_url(video_id), getcomments=True, extractor_args={"youtube": {**asked, "player_client": ["android_vr"]}}
        )
    except RateLimited:
        raise
    except YouTubeError:
        info = extract(watch_url(video_id), getcomments=True, extractor_args={"youtube": asked})

    threads: dict[str, dict] = {}
    for raw in info.get("comments") or []:
        comment = {
            "author": raw.get("author") or "(unknown)",
            "text": raw.get("text") or "",
            "likes": raw.get("like_count") or 0,
            "when": raw.get("_time_text") or "",
            "owner": bool(raw.get("author_is_uploader")),
            "pinned": bool(raw.get("is_pinned")),
            "replies": [],
        }
        # The ID of a reply, also of a reply to a reply, is "<ID of the top-level comment>.<its own>".
        root, _, reply = (raw.get("id") or "").partition(".")
        if not reply:
            threads[root] = comment
        elif root in threads and (comment["owner"] or not owner_only):
            threads[root]["replies"].append(comment)

    found = [t for t in threads.values() if not owner_only or t["owner"] or t["replies"]]
    if sort == "likes":
        found.sort(key=lambda t: t["likes"], reverse=True)
    for thread in found:
        thread["replies"] = thread["replies"][:per_comment]
    return found[:limit]


def parse_time(value: str) -> float:
    value = value.strip()
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?", value):
        raise YouTubeError(f"Not a time: {value!r}. Use seconds, M:SS or H:MM:SS.")
    seconds = 0.0
    for part in value.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def picture_format(formats: list[dict]) -> dict:
    """The sharpest picture up to 1080p, or the smallest one above that."""
    pictures = [f for f in formats if f.get("vcodec") not in (None, "none") and f.get("height") and f.get("url")]
    if not pictures:
        raise YouTubeError("YouTube offers no picture stream for this video.")
    fitting = [f for f in pictures if f["height"] <= 1080]
    if not fitting:
        return min(pictures, key=lambda f: f["height"])
    # Same picture, different waiting time: HLS with H.264 opened in about 4 s, AV1 over https in up to 14 s.
    return max(fitting, key=lambda f: (f["height"], f["vcodec"].startswith("avc1"), "m3u8" in f.get("protocol", "")))


def frame(video: Video, seconds: float, width: int = 1280) -> bytes:
    """One picture of the video as JPEG. Only the part around that moment is downloaded."""
    if video.duration and seconds > video.duration:
        raise YouTubeError(f"The video is only {clock(video.duration)} long.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise YouTubeError("Taking a frame needs ffmpeg, which was not found on this computer.")
    # Not extract_video: the stream addresses of its quick client answer 403.
    source = picture_format(extract(video.url).get("formats") or [])
    headers = "".join(f"{k}: {v}\r\n" for k, v in (source.get("http_headers") or {}).items())
    command = [
        ffmpeg, "-loglevel", "error", "-headers", headers, "-ss", str(seconds), "-i", source["url"],
        "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-f", "image2", "-c:v", "mjpeg", "-q:v", "3", "pipe:1",
    ]  # fmt: skip
    try:
        # stdin must be closed to ffmpeg: it is the MCP connection.
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired as e:
        raise YouTubeError("Taking the frame took longer than a minute.") from e
    if not done.stdout:
        _log.warning("ffmpeg: %s", done.stderr.decode(errors="replace")[-500:])
        raise YouTubeError("No frame could be read at this time. Try a slightly earlier one.")
    return done.stdout
