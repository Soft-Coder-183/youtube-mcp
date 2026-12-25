"""Everything that asks YouTube for something other than captions, through yt-dlp."""

import logging
import re
import time
from urllib.parse import parse_qs, urlparse

import yt_dlp

from .errors import RateLimited, YouTubeError, from_yt_dlp
from .models import Chapter, Video

_log = logging.getLogger(__name__)
_VIDEO_TTL = 3600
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
    return Video(
        id=info["id"],
        title=info.get("title") or "(no title)",
        channel=info.get("channel") or info.get("uploader") or "",
        url=watch_url(info["id"]),
        duration=info.get("duration"),
        views=info.get("view_count"),
        likes=info.get("like_count"),
        upload_date=f"{date[:4]}-{date[4:6]}-{date[6:]}" if date else None,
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


def get_video(value: str) -> Video:
    video_id = parse_video_id(value)
    cached = _videos.get(video_id)
    if cached and time.monotonic() - cached[0] < _VIDEO_TTL:
        return cached[1]
    video = to_video(extract_video(watch_url(video_id)))
    _videos[video_id] = (time.monotonic(), video)
    return video
