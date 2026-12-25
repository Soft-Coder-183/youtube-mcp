"""Choosing, downloading and caching caption tracks."""

import contextlib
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
        self._refusals = 0
        self._until = -math.inf

    def check(self) -> int:
        """Raise while the hold lasts. Returns a number to hand to delivered()."""
        left = self._until - self._clock()
        if left > 0:
            raise RateLimited(
                f"YouTube is limiting caption downloads from this computer. Try again in {math.ceil(left / 60)} min; "
                "retrying earlier makes it last longer. Videos read before still work."
            )
        return self._refusals

    def refused(self) -> None:
        with self._lock:
            if self._clock() < self._until:
                return  # a parallel request that met the same limit
            self._until = self._clock() + min(600 * 2**self._strikes, 3600)
            self._strikes += 1
            self._refusals += 1

    def delivered(self, started: int) -> None:
        with self._lock:
            if started != self._refusals:
                return  # it began before the refusal, so it says nothing about the limit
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


_CHINESE_SCRIPT = {"hant": "hant", "tw": "hant", "hk": "hant", "mo": "hant", "hans": "hans", "cn": "hans", "sg": "hans"}


def _script(lang: str) -> str | None:
    """Traditional or simplified, for Chinese. Someone who asks for one often cannot use the other."""
    if _base(lang) != "zh":
        return None
    return next((_CHINESE_SCRIPT[p] for p in re.split(r"[-_]", lang.lower())[1:] if p in _CHINESE_SCRIPT), None)


def _fits(wanted: str, offered: str) -> bool:
    scripts = {_script(wanted), _script(offered)} - {None}
    return _base(wanted) == _base(offered) and len(scripts) < 2


def available_tracks(video: Video) -> list[Track]:
    """Manual tracks and the automatic track of the spoken language. YouTube's machine translations are left out."""
    tracks = [Track(k, "manual", k) for k in video.manual_langs if k != "live_chat"]
    spoken = [k for k in video.auto_langs if k.endswith("-orig")]
    if not spoken and video.language in video.auto_langs:
        spoken = [video.language]
    return tracks + [Track(k.removesuffix("-orig"), "auto", k) for k in spoken]


def pick_track(video: Video, lang: str | None) -> Track:
    tracks = available_tracks(video)
    if not tracks:
        raise YouTubeError("This video has no captions. get_summary can watch the video itself instead.")
    wanted = lang or original_language(video)
    if wanted:
        exact = [t for t in tracks if t.lang.lower() == wanted.lower()]
        close = [t for t in tracks if _fits(wanted, t.lang)]
        # Manual tracks come first in `tracks`. For "en" a manual "en-US" beats an automatic "en", but for "pt-BR" an
        # automatic "pt-BR" beats a manual "pt-PT".
        specific = _base(wanted) != wanted.lower()
        exact_manual = [t for t in exact if t.kind == "manual"]
        if found := exact_manual or (exact if specific else []) or close:
            return found[0]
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
        started = HOLD.check()
        try:
            content = _fetch(video, track, fmt)
        except RateLimited:
            HOLD.refused()
            raise
        HOLD.delivered(started)
        return content


def _cache_name(video_id: str) -> str:
    # Hex, because Windows ignores case in file names and video IDs do not.
    return video_id.encode().hex()


def _cache_file(video: Video, track: Track) -> Path:
    key = re.sub(r"[^\w-]", "_", track.key)
    return CACHE_DIR / f"{_cache_name(video.id)}.{track.kind}.{key}.json"


def is_cached(video_id: str) -> bool:
    return any(CACHE_DIR.glob(f"{_cache_name(video_id)}.*.json"))


def _store(file: Path, segments: list[Segment]) -> None:
    """Best effort: Windows refuses to replace a file that another call has open, and the text is already here."""
    partial = file.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps([[s.start, s.text] for s in segments], ensure_ascii=False), "utf8")
        partial.replace(file)
    except OSError:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)


def get_segments(video: Video, lang: str | None = None) -> tuple[Track, list[Segment]]:
    track = pick_track(video, lang)
    file = _cache_file(video, track)
    try:
        return track, [Segment(start, text) for start, text in json.loads(file.read_text("utf8"))]
    except (OSError, ValueError):
        pass
    try:
        data = json.loads(download(video, track, "json3"))
    except ValueError as e:
        raise YouTubeError("YouTube sent an unreadable caption file.") from e
    segments = parse_json3(data)
    if not segments:
        raise YouTubeError("The caption track is empty. get_summary can watch the video itself instead.")
    _store(file, segments)
    return track, segments


_raw: dict[tuple[str, str, str, str], str] = {}


def get_raw(video: Video, lang: str | None, fmt: Format) -> tuple[Track, str]:
    """A subtitle file as YouTube delivers it. The last few are kept, so reading in parts asks YouTube once."""
    track = pick_track(video, lang)
    key = (video.id, track.kind, track.key, fmt)
    if key not in _raw:
        content = download(video, track, fmt)
        while len(_raw) >= 8:
            _raw.pop(next(iter(_raw)))
        _raw[key] = content
        return track, content
    return track, _raw[key]
