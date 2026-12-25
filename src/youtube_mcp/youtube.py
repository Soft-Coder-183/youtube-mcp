"""Everything that asks YouTube for something other than captions, through yt-dlp."""

import re
from urllib.parse import parse_qs, urlparse

from .errors import YouTubeError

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
