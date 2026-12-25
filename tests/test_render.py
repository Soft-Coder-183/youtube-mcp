import re

import pytest

from youtube_mcp.errors import YouTubeError
from youtube_mcp.models import Chapter, Segment
from youtube_mcp.render import clock, in_chapter, page, transcript

SEGS = [Segment(0, "hello"), Segment(5, "world."), Segment(65, "second part")]


@pytest.mark.parametrize("seconds,text", [(65.9, "1:05"), (3723, "1:02:03"), (0, "0:00")])
def test_clock(seconds, text):
    assert clock(seconds) == text


def test_chapters_become_headings():
    out = transcript(SEGS, [Chapter("Intro", 0, 60), Chapter("Main", 60, None)])
    assert out == "## Intro\n\nhello world.\n\n## Main\n\nsecond part"


def test_text_before_first_chapter_is_kept():
    out = transcript(SEGS, [Chapter("Main", 60, None)])
    assert out.startswith("hello world.") and "## Main\n\nsecond part" in out


def test_timestamps():
    assert "[1:05] second part" in transcript(SEGS, [], timestamps=True)


def test_plain_has_no_times():
    assert not re.search(r"\d+:\d\d", transcript(SEGS, []))


def test_long_text_without_chapters_gets_paragraphs():
    segs = [Segment(i, f"word{i} end.") for i in range(400)]
    out = transcript(segs, [])
    assert "\n\n" in out and all(f"word{i} " in out for i in range(400))


def test_captions_without_punctuation_get_paragraphs_too():
    out = transcript([Segment(i, "word word word") for i in range(400)], [])
    assert max(len(p) for p in out.split("\n\n")) < 1000


def test_in_chapter_ends_where_the_next_one_starts():
    chapters = [Chapter("Intro", 0, None), Chapter("Main", 60, None)]
    assert in_chapter(SEGS, chapters, 1) == SEGS[:2]
    assert in_chapter(SEGS, chapters, 2) == SEGS[2:]


def test_pages_join_back_to_the_whole():
    text = "\n\n".join(f"Paragraph {i}. " + "x" * 90 for i in range(100))
    parts, cur = [], 0
    while cur is not None:
        part, cur = page(text, cur, 1000)
        assert len(part) <= 1000
        parts.append(part)
    assert "".join(parts) == text


def test_pages_break_between_paragraphs():
    part, _ = page("a" * 60 + "\n\n" + "b" * 60, 0, 100)
    assert part == "a" * 60 + "\n\n"


def test_unbroken_text_still_pages():
    assert page("x" * 250, 100, 100) == ("x" * 100, 200)


@pytest.mark.parametrize("cursor", [99, -1, 3])
def test_page_cursor_out_of_range(cursor):
    with pytest.raises(YouTubeError):
        page("abc", cursor)
