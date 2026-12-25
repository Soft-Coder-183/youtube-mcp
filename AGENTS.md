# YouTube MCP

A local MCP server (Python, stdio) that lets AI agents find, read and summarize YouTube videos. For the owner's own agents:
Claude Code, Codex, Antigravity. Version 0.1.0, 2026-12-25. Details: `HANDOVER.md` (read the relevant section when needed).

## Commands
- Install: `uv sync`
- Test: `uv run pytest` (no network), `uv run pytest -m live` (real requests, about 1 minute)
- Run by hand: `.venv\Scripts\python.exe -I -m youtube_mcp` (speaks MCP on stdin and stdout)
- Build and connect agents: `BUILD.md`

## Layout
- `src/youtube_mcp/server.py`: the 14 tools and the instructions agents see
- `src/youtube_mcp/youtube.py`: everything through yt-dlp except captions; `captions.py`: tracks, cache, rate limit hold
- `src/youtube_mcp/render.py`: text only (chapters, parts, search); `summary.py`: Gemini
- `agents/youtube-summarizer.md`: Claude Code subagent; the installed copy is in `~/.claude/agents/`
- `docs/superpowers/`: design and plan

## Code conventions
- Tools are thin, return Markdown text, and use the `@tool` decorator. Failures are `YouTubeError` with a message for the agent.
- Every answer stays within `MAX_CHARS`.
- Test first. Unit tests make no network calls.

## Rules
- Never print to stdout and never let a child process inherit stdin: both carry the MCP protocol.
- Never return a machine-translated track as the original, and never skip an unreadable video silently.
- Never retry after a rate limit. Never write `GEMINI_API_KEY` to a file, log or message.
- Load `yt_dlp` and `google.genai` inside functions: they slow down the start.

## Commits and versions
- English, one topic per commit, files staged by name. Version source: `pyproject.toml`. Notes: `CHANGELOG.md`.
- After every job, update this file and `HANDOVER.md` (handoff skill).

## In HANDOVER.md
- Captions: before touching track choice, cache or the hold
- Environment and pitfalls: before changing yt-dlp options or how agents start the server
- Open work: what is untested
