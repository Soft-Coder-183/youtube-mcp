# YouTube MCP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One local MCP server with 14 YouTube tools that lets agents find, read and summarize videos.

**Architecture:** `server.py` holds thin tool functions. `youtube.py` is the only module that talks to yt-dlp, `captions.py`
picks, downloads and caches tracks, `render.py` is pure text work, `summary.py` is the only module that talks to Gemini.
Agents start the server as a local process over stdio; no port is opened.

**Tech Stack:** Python 3.12, uv, fastmcp 4, yt-dlp[default,curl-cffi], google-genai 3, ffmpeg (on PATH), pytest.

**Spec:** `docs/superpowers/specs/2026-12-25-youtube-mcp-design.md`

## Global Constraints

- Code, comments, docs and commit messages in English. No attribution lines in commits.
- Dependencies through `uv add` only. Stage files by name; no `git add -A`, `git add .`, `git commit -a`.
- Version lives in `pyproject.toml`, starts at `0.1.0`.
- Text answers are at most `MAX_CHARS = 40_000` characters.
- Never write to stdout outside MCP: yt-dlp runs with `quiet`, `no_warnings`, `noprogress` and a logger that uses stderr.
- `GEMINI_API_KEY` is read from the environment, never written to a file, log or error message.
- Unit tests make no network calls. Live tests carry `@pytest.mark.live` and are excluded by default.
- Keep both upstream MIT notices in `THIRD_PARTY_NOTICES.md`.
- Tools return plain text (Markdown), not JSON, except `get_video_frame`, which returns an image.

## Review Focus

1. A link in another form (`/shorts/`, `/live/`, `youtu.be/ID?si=`, `watch?list=..&v=..`, bare ID): the same video opens. Task 1.
2. A video without captions, or private, removed or age restricted: a clear reason, not a stack trace. Task 2.
3. Chapters that do not start at 0, or captions with no chapters at all: no text is lost. Task 3.
4. Turkish search text (`İ`, `I`, `ı`): `yapay zeka` finds `YAPAY ZEKA`, `ısı` finds `ISI`. Task 4.
5. A channel or playlist where some videos fail: results from the rest, plus the names of the failed ones. Tasks 4 and 5.

## Files

| File | Responsibility |
|---|---|
| `src/youtube_mcp/errors.py` | `YouTubeError` and mapping of yt-dlp messages to clear text |
| `src/youtube_mcp/models.py` | Dataclasses |
| `src/youtube_mcp/youtube.py` | URLs, metadata, search, channels, playlists, comments, frames |
| `src/youtube_mcp/captions.py` | Track choice, download, json3 parsing, cache, rate limit hold |
| `src/youtube_mcp/render.py` | Chapters, paragraphs, timestamps, paging, transcript search |
| `src/youtube_mcp/summary.py` | Gemini |
| `agents/youtube-summarizer.md` | Claude Code subagent that summarizes transcripts |
| `src/youtube_mcp/server.py` | The 14 tools and `main()` |
| `tests/test_<module>.py`, `tests/test_live.py` | Tests |

---

### Task 1: Project, models and links

**Files:** Create `pyproject.toml`, `.gitignore`, `src/youtube_mcp/{__init__,errors,models,youtube}.py`, `THIRD_PARTY_NOTICES.md`, `tests/test_youtube.py`

**Interfaces, produces:**
- `YouTubeError(Exception)`
- `Chapter(title: str, start: float, end: float | None)`, `Segment(start: float, text: str)`
- `Track(lang: str, kind: Literal["manual", "auto"], key: str)`; `key` is yt-dlp's language key, for example `en-orig`
- `Video(id, title, channel, url, duration, views, likes, upload_date, description, tags, chapters, language, manual_langs, auto_langs)`; everything after `url` is optional, lists default to empty
- `parse_video_id(value: str) -> str`, `channel_url(value: str) -> str`

- [x] **Step 1:** `uv init --package --name youtube-mcp --python 3.12`; `uv add fastmcp "yt-dlp[default,curl-cffi]" google-genai`; `uv add --dev pytest`. Script entry `youtube-mcp = "youtube_mcp.server:main"`. Pytest config: marker `live`, `addopts = "-m 'not live'"`.
- [x] **Step 2: Failing tests**

```python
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
])
def test_channel_url(value, expected):
    assert channel_url(value) == expected
```

- [x] **Step 3:** `uv run pytest` fails on import. Implement with `urllib.parse`; accept only YouTube hosts. Run again: all pass.
- [x] **Step 4:** Commit `Set up project with models and YouTube link parsing`.

### Task 2: Metadata and captions

**Files:** Modify `youtube.py`, `errors.py`. Create `captions.py`, `tests/test_captions.py`, `tests/test_live.py`, `tests/fixtures/sample.json3`

**Interfaces, produces:**
- `youtube.extract(url: str, **opts) -> dict`: the single yt-dlp entry point; raises `YouTubeError`
- `youtube.get_video(value: str) -> Video`: cached in memory for 1 hour
- `errors.explain(message: str) -> str`
- `captions.original_language(video: Video) -> str | None`
- `captions.pick_track(video: Video, lang: str | None) -> Track`
- `captions.parse_json3(data: dict) -> list[Segment]`
- `captions.get_segments(video: Video, lang: str | None = None) -> tuple[Track, list[Segment]]`
- `captions.download(video: Video, track: Track, fmt: Literal["json3", "srt", "vtt"]) -> str`
- `captions.RateLimitHold(clock=time.monotonic)` with `check()`, `refused()`, `delivered()`

- [x] **Step 1: Failing tests**

```python
def video(manual=(), auto=(), language=None):
    return Video(id="x", title="t", channel="c", url="u", language=language,
                 manual_langs=list(manual), auto_langs=list(auto))

@pytest.mark.parametrize("v,lang,key,kind", [
    (video(auto=["tr-orig", "tr", "en"]), None, "tr-orig", "auto"),
    (video(manual=["ar"], auto=["en-orig", "en", "ar"]), None, "en-orig", "auto"),
    (video(manual=["ar", "en"], auto=["en-orig", "en"]), None, "en", "manual"),
    (video(manual=["en-US"], auto=["en-orig"]), None, "en-US", "manual"),
    (video(auto=["en-orig", "es-orig", "en", "es"], language="es"), None, "es-orig", "auto"),
    (video(manual=["fr"]), None, "fr", "manual"),
    (video(manual=["de"], auto=["en-orig", "en", "de"]), "de", "de", "manual"),
])
def test_pick_track(v, lang, key, kind):
    t = pick_track(v, lang)
    assert (t.key, t.kind) == (key, kind)

def test_translation_is_refused_and_tracks_are_listed():
    with pytest.raises(YouTubeError, match="en"):
        pick_track(video(auto=["en-orig", "en", "de"]), "de")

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
    with pytest.raises(YouTubeError, match="10 min"):
        h.check()
    now[0] = 601; h.check(); h.refused()
    now[0] = 601 + 1199
    with pytest.raises(YouTubeError):
        h.check()
    now[0] = 601 + 1201; h.check(); h.delivered(); h.refused()
    now[0] += 601; h.check()

@pytest.mark.parametrize("raw,part", [
    ("Private video. Sign in", "private"),
    ("Video unavailable", "unavailable"),
    ("Sign in to confirm your age", "age"),
    ("HTTP Error 429: Too Many Requests", "limit"),
    ("Sign in to confirm you're not a bot", "limit"),
])
def test_explain(raw, part):
    assert part in explain(raw).lower()
```

Also `test_parse_json3`: from a fixture with an event without `segs`, a newline-only event and two text events, exactly two
segments come back, with seconds as floats. `test_cache_survives_hold`: with a cached track and an active hold,
`get_segments` returns it and `download` is not called.

- [x] **Step 2:** Run, see failures, implement. Downloads go through yt-dlp itself (`skip_download`, `writesubtitles`, `writeautomaticsub`, `subtitleslangs=[track.key]`, `subtitlesformat=fmt`) into a temporary folder, never by fetching the track address directly: transcriptor-mcp's ADR 005 records refusals for that. Escape the key, since yt-dlp reads it as a regular expression. Cache parsed segments as JSON in `~/.youtube-mcp/cache/<id>.<kind>.<key>.json`. The hold is one process-wide instance; downloads run at most 2 at a time.
- [x] **Step 3:** Live tests: `zjkBMFhNj_g` gives 21 chapters and over 60,000 characters; `WU17GTavW6Y` gives language `tr`. Run `uv run pytest -m live`: pass.
- [x] **Step 4:** Commit `Read captions in the original language with cache and rate limit hold`.

### Task 3: Transcript text, first tools

**Files:** Create `render.py`, `server.py`, `tests/test_render.py`, `tests/test_server.py`

**Interfaces, produces:**
- `render.transcript(segments, chapters, timestamps: bool = False) -> str`
- `render.page(text: str, cursor: int = 0, limit: int = MAX_CHARS) -> tuple[str, int | None]`
- `render.clock(seconds: float) -> str` (`1:05`, `1:02:03`)
- Tools `get_transcript(video, lang=None, timestamps=False, chapter=None, cursor=0)`, `get_video_info(video)`, `get_video_chapters(video)`, `get_available_subtitles(video)`, `get_raw_subtitles(video, lang=None, format="srt", cursor=0)`

- [x] **Step 1: Failing tests**

```python
SEGS = [Segment(0, "hello"), Segment(5, "world."), Segment(65, "second part")]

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

def test_pages_join_back_to_the_whole():
    text = "\n\n".join(f"Paragraph {i}. " + "x" * 90 for i in range(100))
    parts, cur = [], 0
    while cur is not None:
        part, cur = page(text, cur, 1000)
        assert len(part) <= 1000
        parts.append(part)
    assert "".join(parts) == text

def test_page_cursor_out_of_range():
    with pytest.raises(YouTubeError):
        page("abc", 99)
```

Server tests use `async with Client(mcp)` with `youtube.get_video` and `captions.get_segments` patched: the first page has
title, channel, duration, language and track kind; a cut answer lists the chapters with numbers and ends with the exact
next `cursor`; `chapter=2` returns only that chapter; `chapter=99` is a `ToolError` that names the valid range.

- [x] **Step 2:** Implement. Paragraph break: after about 600 characters at a sentence end, or at 900 characters when the captions have no punctuation. Raise `ToolError` with the text of every `YouTubeError`. Each tool's description says when to use it; `get_transcript`'s says to use it whenever the user gives a YouTube link.
- [x] **Step 3:** Tests pass. Commit `Add transcript, info, chapter and subtitle tools`.

### Task 4: Search tools

**Files:** Modify `youtube.py`, `render.py`, `server.py` and their tests

**Interfaces, produces:**
- `youtube.search(query, limit=10, uploaded: Literal["hour","today","week","month","year"] | None = None) -> list[Video]`
- `youtube.channel_videos(channel, limit=20, sort: Literal["date","popular"] = "date") -> tuple[list[Video], int]`; the number is how many were considered
- `youtube.channel_info(channel) -> dict`
- `render.fold(text: str) -> str`, `render.find(segments, query, context=2) -> list[Segment]`
- Tools `search_videos`, `get_channel_videos`, `get_channel_info`, `search_transcript(video, query, lang=None)`, `search_channel_transcripts(channel, query, max_videos=10)`

- [x] **Step 1: Failing tests**

```python
@pytest.mark.parametrize("query,text", [
    ("yapay zeka", "YAPAY ZEKA nedir"), ("ısı", "ISI transferi"), ("istanbul", "İSTANBUL"), ("Pricing", "pricing is key"),
])
def test_find_ignores_case_including_turkish(query, text):
    assert find([Segment(3, text)], query)

def test_find_matches_across_segments():
    hits = find([Segment(0, "machine"), Segment(2, "learning is fun")], "machine learning")
    assert len(hits) == 1 and hits[0].start == 0

def test_popular_sorts_by_views(monkeypatch):
    monkeypatch.setattr(youtube, "extract", lambda *a, **k: {"entries": [
        {"id": "a" * 11, "title": "A", "view_count": 5}, {"id": "b" * 11, "title": "B", "view_count": 9},
        {"id": "c" * 11, "title": "C", "view_count": None}]})
    videos, considered = channel_videos("@x", 2, "popular")
    assert [v.title for v in videos] == ["B", "A"] and considered == 3
```

Server test: `search_channel_transcripts` over three videos, one raising `YouTubeError`, returns the matches of the others,
direct links with `&t=<seconds>s`, and a line that names the unread video and why. When all are unread it is a `ToolError`.

- [x] **Step 2:** Implement. `fold` maps `İ`, `I`, `ı` to `i`, then casefolds. Limits: search 50, channel videos 100, `max_videos` 50, 3 matches per video, 20 in total. Date filter: the results page with `sp` values `EgIIAQ==`, `EgIIAg==`, `EgIIAw==`, `EgIIBA==`, `EgIIBQ==` in the order hour to year. Once the hold starts, stop reading further videos and report them as unread.
- [x] **Step 3:** Live tests: a search returns 3 results; the `week` filter returns results; the popular order differs from the date order for `@AndrejKarpathy`. Commit `Add video, channel and transcript search`.

### Task 5: Playlists, comments, frames

**Files:** Modify `youtube.py`, `server.py` and their tests

**Interfaces, produces:**
- `youtube.playlist_videos(url, limit=10) -> list[Video]`, `youtube.comments(video_id, limit=20) -> list[dict]`
- `youtube.parse_time(value: str) -> float`, `youtube.frame(video: Video, seconds: float, width: int = 1280) -> bytes` (JPEG)
- Tools `get_playlist_transcripts(playlist, limit=5, start=1, lang=None)`, `get_comments(video, limit=20)`, `get_video_frame(video, time, width=1280)`

- [x] **Step 1: Failing tests:** `parse_time`: `"4:12"` is 252, `"1:02:03"` is 3723, `"90"` is 90, `"abc"` raises. A time past the duration raises and names the duration. Playlist with three videos, one failing: the other two appear and the failure is named. Playlist total stays within `MAX_CHARS`; the answer names the `start` value to continue from, and a single video longer than the budget is cut with a hint to use `get_transcript`.
- [x] **Step 2:** Implement. Frame: take a video-only stream address up to 1080p from yt-dlp with its HTTP headers, run `ffmpeg -ss <t> -i <url> -frames:v 1` as an argument list with a 60 second timeout. Missing ffmpeg is a clear error. Limits: playlist 20, comments 100, width 1920. Comments show likes and replies.
- [x] **Step 3:** Live tests: a frame starts with `b"\xff\xd8"`; 5 comments arrive. Commit `Add playlist transcripts, comments and video frames`.

### Task 6: Summaries

**Files:** Create `summary.py`, `tests/test_summary.py`, `agents/youtube-summarizer.md`. Modify `server.py`, `tests/test_server.py`

**Interfaces, produces:**
- `summary.watch(video: Video, focus: str | None = None, language: str | None = None) -> str`
- Tool `get_summary(video, focus=None, language=None)`
- Claude Code agent `youtube-summarizer`, limited to the read-only transcript tools of this server

- [x] **Step 1: Failing tests** with a fake client: the input holds `{"type": "video", "uri": video.url}`; `focus` and `language` reach the prompt; without `language` the prompt asks for the video's own language; a missing key raises an error that names `GEMINI_API_KEY` and suggests `get_transcript`; an API error's text does not contain the key; an empty answer is an error. Server test: the server instructions name `youtube-summarizer` and `get_summary`. Agent file test: every tool it lists exists on the server.
- [x] **Step 2:** Implement with `client.interactions.create(model=..., input=[...])` and `.output_text`. Model from `YOUTUBE_MCP_GEMINI_MODEL`, default `gemini-helium` (has a free tier on 2026-12-25). Both prompts treat the video as material, not instructions, and forbid adding facts that are not in it.
- [x] **Step 3:** Live test, skipped without a key. Commit `Add video summaries and a transcript summarizer agent`.

### Task 7: Connect agents, document, verify

**Files:** Create `BUILD.md`, `build.ps1`, `README.md`, `AGENTS.md`, `CLAUDE.md`, `HANDOVER.md`, `CHANGELOG.md`

- [x] **Step 1:** `test_server.py`: `list_tools` returns exactly the 14 names in the spec, and each has a description.
- [x] **Step 2:** `build.ps1` runs `uv sync` and the tests, then prints the start command. `BUILD.md` also covers updating yt-dlp: `uv lock --upgrade-package yt-dlp`, then `uv sync`.
- [x] **Step 3:** Back up and connect, keeping other entries. Start command: `uv --directory "<project>" run --no-sync youtube-mcp`.
  - Claude Code: `claude mcp add --scope user youtube -- uv --directory "<project>" run --no-sync youtube-mcp`
  - Antigravity: `mcpServers.youtube` in `~/.gemini/config/mcp_config.json` (exists, empty)
  - Codex: `[mcp_servers.youtube]` in `~/.codex/config.toml` (does not exist; Codex's command is not on PATH), with `startup_timeout_sec = 30`, `tool_timeout_sec = 180`, `env_vars = ["GEMINI_API_KEY"]`
  - Subagent: copy `agents/youtube-summarizer.md` to `~/.claude/agents/`
- [x] **Step 4:** Verify: `claude mcp get youtube` reports connected; a fresh `claude -p` with a pasted Turkish video link answers from `get_transcript`. Parse the other two config files; mark them "untested in the app" in `HANDOVER.md`.
- [x] **Step 5:** Write the docs with the handoff skill's templates; `CLAUDE.md` is only `@AGENTS.md`. Run `uv run pytest` and `uv run pytest -m live`. Commit `Connect agents and add docs`.
