# YouTube MCP: Handover

A local MCP server that lets the owner's agents read YouTube. This document lets an agent pick the project up without the
earlier conversations.

- **Owner:** Eren; converses in Turkish, project language is English
- **Repo:** https://github.com/Soft-Coder-183/youtube-mcp (public)
- **Status:** 0.1.0, unreleased (2026-12-25)

## Architecture

```
agent -> stdio -> server.py -> youtube.py, captions.py -> yt-dlp -> YouTube
                            -> summary.py -> Gemini (watches the video)
```

- **Stack:** Python 3.12, FastMCP 4, yt-dlp, google-genai (Interactions API), ffmpeg for frames
- **Key decisions:** one server instead of two, because agents choose badly between overlapping tools. Ported from
  yt-mcp-server and transcriptor-mcp instead of proxying them. Design: `docs/superpowers/specs/`.
- **Two ways to summarize:** an MCP server cannot start a subagent, so the first way is an agent file plus the server's
  instructions. The second is the tool `get_summary`.

## Captions

- With no `lang`: manual track in the spoken language, else the automatic one. `<lang>-orig` marks the automatic track of the
  spoken language, else the plain key equal to the language YouTube reports. All others are machine translations and are
  never used. A specific `lang` such as `pt-BR` prefers an exact track of any kind; the two Chinese scripts never replace each
  other.
- Cache: `~/.youtube-mcp/cache`, one JSON per track, never expires. File names hold the video ID in hex, because Windows
  ignores case and video IDs do not. Safe to delete.
- After a 429 only cached transcripts are read, and no captions are asked for during 10, 20, 40, then 60 minutes. The state is per process, so two agents do not
  share it.

## Build and test

- `tests/test_live.py` uses real videos. If one fails, check first whether the video still exists.
- The Gemini tests use a stand-in; `pytest -m live` asks the real one when `GEMINI_API_KEY` is set.

## Rules

Rules, commands and commit/version practice are in `AGENTS.md`; not repeated here.

## Environment and pitfalls

- **Quick client:** yt-dlp's `android_vr` client gives captions and metadata in 1.5 s against 6 s for the default ones. Its
  stream addresses answer 403, so frames use the default clients.
- **max_comments** must be a list of four strings. One string `"5,5,0,0"` is silently read as no limit.
- **Comment options:** YouTube can only order by top and newest. Most liked and channel owner only are picked here from the
  first 50 comments. Each comment with replies costs one request: many scans of 100 in a row led to a rate limit
  (2026-12-25), so keep `COMMENT_SCAN` low and space out live tests.
- **Subscriber count** is missing on channel pages in yt-dlp 2026.12.12; it is read from the channel's first video.
- **Popular order:** YouTube ignores `sort=p`, so the 200 newest videos are sorted here.
- **Gemini's speed varies:** a 30 minute video took 73 s once and over 170 s another time, a 19 second one 49 s. A call waits
  160 s, then the request goes on in a thread and the next call with the same arguments picks it up. Answers are kept until
  the server closes.
- **Gemini client** closes when garbage collected: keep it in a variable during the request.
- **Start takes about 8 s**, mostly importing FastMCP, and about 20 s the first time.
  A `youtube-summarizer` started in the first seconds of a Claude Code session is refused ("zero tools"); asking again works.
- **`-I` in the start command** keeps Python from importing files that happen to lie in the agent's folder.
- **Two ways to install:** others run it with `uvx` straight from GitHub (README), so whatever is pushed to `main` is what they
  get. The owner's agents run this folder's `.venv`. The first `uvx` start took 39 s on 2026-12-25, later ones about 7 s.
- `uv sync` can fail while an agent holds files in `.venv` open. Close the agents first.
- The start command holds the full path of this folder: connect again after moving it.

## Open work

- Codex: configured on 2026-12-25, but no Codex program was found on this computer.
- Antigravity: its CLI `agy` lists the server and its agent tried to call it (2026-12-25). The call itself waits for the user's
  permission in the app, so a complete run is untested.
- `get_summary`: worked with a real key on 2026-12-25; its "still watching" path is tested only with a stand-in.
