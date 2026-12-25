"""Choosing, downloading and caching caption tracks."""

import json
import math
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from . import youtube
from .errors import RateLimited, YouTubeError
from .models import Segment, Track, Video

CACHE_DIR = Path.home() / ".youtube-mcp" / "cache"
Format = Literal["json3", "srt", "vtt"]


class RateLimitHold:
    """After a refusal, stop asking for 10 minutes, then 20, 40 and at most 60.

    The idea comes from transcriptor-mcp: YouTube's limit follows the network address, and every further request while
    it lasts makes it last longer.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._strikes = 0
        self._until = -math.inf

    def check(self) -> None:
        left = self._until - self._clock()
        if left > 0:
            raise RateLimited(
                f"YouTube is limiting caption downloads from this computer. Try again in {math.ceil(left / 60)} min; "
                "retrying earlier makes it last longer. Videos read before still work."
            )

    def refused(self) -> None:
        with self._lock:
            if self._clock() < self._until:
                return  # a parallel request that met the same limit
            self._until = self._clock() + min(600 * 2**self._strikes, 3600)
            self._strikes += 1

    def delivered(self) -> None:
        with self._lock:
            self._strikes = 0
            self._until = -math.inf


HOLD = RateLimitHold()
_slots = threading.Semaphore(2)


def _base(lang: str) -> str:
    return re.split(r"[-_]", lang)[0].lower()


def original_language(video: Video) -> str | None:
    """The language spoken in the video, if YouTube says so."""
    spoken = [k.removesuffix("-orig") for k in video.auto_langs if k.endswith("-orig")]
    if len(spoken) == 1:
        return spoken[0]
    return video.language


def _match(lang: str, keys: list[str]) -> str | None:
    exact = [k for k in keys if k.lower() == lang.lower()]
    return next(iter(exact or [k for k in keys if _base(k) == _base(lang)]), None)


def available_tracks(video: Video) -> list[Track]:
    """Manual tracks and the automatic track of the spoken language. YouTube's machine translations are left out."""
    tracks = [Track(k, "manual", k) for k in video.manual_langs if k != "live_chat"]
    spoken = [k for k in video.auto_langs if k.endswith("-orig")]
    if not spoken and video.language and (key := _match(video.language, video.auto_langs)):
        spoken = [key]
    return tracks + [Track(k.removesuffix("-orig"), "auto", k) for k in spoken]


def pick_track(video: Video, lang: str | None) -> Track:
    tracks = available_tracks(video)
    if not tracks:
        raise YouTubeError("This video has no captions. get_summary can watch the video itself instead.")
    wanted = lang or original_language(video)
    if wanted:
        for kind in ("manual", "auto"):
            of_kind = {t.key.removesuffix("-orig"): t for t in tracks if t.kind == kind}
            if key := _match(wanted, list(of_kind)):
                return of_kind[key]
    elif len(tracks) == 1:
        return tracks[0]
    listed = ", ".join(f"{t.lang} ({t.kind})" for t in tracks)
    problem = f"No captions in {wanted!r}" if wanted else "The original language is unknown"
    raise YouTubeError(f"{problem}. Pass lang with one of these: {listed}.")


def parse_json3(data: dict) -> list[Segment]:
    segments = []
    for event in data.get("events", []):
        text = " ".join("".join(s.get("utf8", "") for s in event.get("segs") or []).split())
        if text:
            segments.append(Segment(event.get("tStartMs", 0) / 1000, text))
    return segments


def _fetch(video: Video, track: Track, fmt: Format) -> str:
    # yt-dlp downloads the track itself. Fetching the track address with another client gets refused more often
    # (transcriptor-mcp, ADR 005).
    with tempfile.TemporaryDirectory() as folder:
        youtube.extract_video(
            video.url,
            download=True,
            writesubtitles=track.kind == "manual",
            writeautomaticsub=track.kind == "auto",
            subtitleslangs=[re.escape(track.key)],
            subtitlesformat=fmt,
            outtmpl=os.path.join(folder, "track.%(ext)s"),
        )
        files = list(Path(folder).glob(f"*.{fmt}"))
        if not files:
            raise YouTubeError("YouTube listed this caption track but did not deliver it.")
        return files[0].read_text("utf8")


def download(video: Video, track: Track, fmt: Format) -> str:
    with _slots:
        HOLD.check()
        try:
            content = _fetch(video, track, fmt)
        except RateLimited:
            HOLD.refused()
            raise
        HOLD.delivered()
        return content


def _cache_file(video: Video, track: Track) -> Path:
    # Hex, because Windows ignores case in file names and video IDs do not.
    key = re.sub(r"[^\w-]", "_", track.key)
    return CACHE_DIR / f"{video.id.encode().hex()}.{track.kind}.{key}.json"


def get_segments(video: Video, lang: str | None = None) -> tuple[Track, list[Segment]]:
    track = pick_track(video, lang)
    file = _cache_file(video, track)
    try:
        return track, [Segment(start, text) for start, text in json.loads(file.read_text("utf8"))]
    except (OSError, ValueError):
        pass
    segments = parse_json3(json.loads(download(video, track, "json3")))
    if not segments:
        raise YouTubeError("The caption track is empty. get_summary can watch the video itself instead.")
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
    partial.write_text(json.dumps([[s.start, s.text] for s in segments], ensure_ascii=False), "utf8")
    partial.replace(file)
    return track, segments


_raw: dict[tuple[str, str, str, str], str] = {}


def get_raw(video: Video, lang: str | None, fmt: Format) -> str:
    """A subtitle file as YouTube delivers it. The last few are kept, so reading in parts asks YouTube once."""
    track = pick_track(video, lang)
    key = (video.id, track.kind, track.key, fmt)
    if key not in _raw:
        content = download(video, track, fmt)
        while len(_raw) >= 8:
            _raw.pop(next(iter(_raw)))
        _raw[key] = content
    return _raw[key]
