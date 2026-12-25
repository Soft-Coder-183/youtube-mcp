"""Errors whose text is shown to the agent as is, and the mapping from yt-dlp's messages to them."""

import re


class YouTubeError(Exception):
    """A failure with a message that is safe and useful to show."""


class RateLimited(YouTubeError):
    """YouTube refuses this address for now. Asking again makes it last longer."""


_RATE_LIMIT = re.compile(r"HTTP Error 429|Too Many Requests|not a bot|rate.?limit", re.I)

_REASONS = [
    (_RATE_LIMIT, "YouTube has put a temporary limit on requests from this computer. Do not retry right away."),
    (re.compile(r"private video", re.I), "This video is private."),
    (re.compile(r"confirm your age|age.restricted", re.I), "This video is age restricted and cannot be read without an account."),
    (re.compile(r"members.only|join this channel", re.I), "This video is for channel members only."),
    (re.compile(r"in your country|geo.?restrict", re.I), "This video is not available in this country."),
    (re.compile(r"video unavailable|has been removed|no longer available|account.*terminated", re.I),
     "This video is unavailable or was removed."),
]


def explain(message: str) -> str:
    """Turn a yt-dlp message into one clear sentence."""
    for pattern, reason in _REASONS:
        if pattern.search(message):
            return reason
    text = re.sub(r"\x1b\[[0-9;]*m", "", message)
    text = re.sub(r"^\s*ERROR:\s*", "", text)
    text = re.sub(r"^\[[^\]]+\]\s*(\S+:\s+)?", "", text)
    return re.split(r"; please report|\. Use --", text)[0].strip().splitlines()[0]


def from_yt_dlp(message: str) -> YouTubeError:
    return (RateLimited if _RATE_LIMIT.search(message) else YouTubeError)(explain(message))
