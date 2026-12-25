# YouTube MCP: design

Status: approved in conversation on 2026-12-25.

## Intent

Agents that cannot watch YouTube (Claude first, also Codex and Antigravity) should be able to read a video when the user
pastes a link, and find and read videos by themselves during research. One MCP server, because choosing between two
overlapping servers is hard for a model.

## Goals

- One local stdio MCP server with 14 tools, merging yt-mcp-server 0.1.2 and transcriptor-mcp (both MIT).
- Transcripts without timestamps by default, split by `## Chapter` headings. Timestamps are an option.
- Two ways to summarize, both keeping the full transcript out of the main agent's context: a subagent that reads the
  transcript, and a video model that watches the video.
- 13 tools work without any API key. Only `get_summary` needs `GEMINI_API_KEY`.

## Non-goals

Remote hosting (claude.ai web, phone), platforms other than YouTube, channel management (upload, analytics), Whisper,
widgets, `open_subtitle_file`, a separate command line tool.

## Anti-goals

- Flooding the agent's context with one call.
- Hiding failures: a video whose captions could not be read is reported, never silently skipped.
- Returning a machine-translated track as if it were the original.

## Tools

| Group | Tool | Behaviour |
|---|---|---|
| Read | `get_transcript` | Plain text with chapter headings; `timestamps`, `lang`, `chapter`, `cursor` options |
| Read | `get_summary` | Gemini watches the video itself; optional `focus` question and output `language` |
| Read | `search_transcript` | Matches with context, timestamp and direct link |
| Read | `get_playlist_transcripts` | Several transcripts within one size budget |
| Discover | `search_videos` | Query, limit, upload date filter |
| Discover | `search_channel_transcripts` | What a channel said about a topic; reports unread videos |
| Discover | `get_channel_videos` | Newest or most viewed |
| Discover | `get_channel_info` | Name, subscribers, description |
| Detail | `get_video_info` | Metadata |
| Detail | `get_video_chapters` | Chapter list with times |
| Detail | `get_comments` | Top comments |
| Detail | `get_video_frame` | One image at a time |
| Files | `get_available_subtitles` | Manual tracks and the original automatic track |
| Files | `get_raw_subtitles` | SRT or VTT, in parts |

## Summaries (added on 2026-12-25 at the user's request)

| Way | How | Needs |
|---|---|---|
| Subagent, the default | `youtube-summarizer` in Claude Code reads the transcript and returns only the summary. Server instructions tell other agents to delegate the same way if they have subagents | Nothing |
| Video model | `get_summary`: Gemini Helium watches the video. For missing captions, or when the screen matters | `GEMINI_API_KEY` |

An MCP server cannot start a subagent, so the first way is an agent definition plus instructions, not a tool. GPT was
considered as the video model and left out: Gemini takes YouTube links directly.

## Rules that matter

- **Original language:** with no `lang`, use the manual track in the original language, else the automatic track in that
  language. A lone `<lang>-orig` automatic track names the original language, else the language YouTube reports.
  Several `-orig` tracks (dubbed video) are settled by the reported language.
- **Explicit `lang`:** manual track, else the original automatic track in that language. Never a machine translation:
  fail and list what exists.
- **Rate limit:** after YouTube answers 429 to a caption download, stop asking for 10 minutes; double on each repeat, up
  to 60. A delivered track clears it. Cached transcripts keep working, and so does metadata.
- **Size:** at most 40,000 characters per answer, with a cursor for the rest. Cut at a paragraph or sentence.
- **Popular:** YouTube ignores the old `sort=p` address, so read up to 200 recent videos and sort by views here. Say how
  many were considered.

## Approaches considered

1. **Port into one Python server (chosen).** Start from the small PyPI code (about 500 lines), fix it, add the missing
   tools. One codebase, no Docker or Node.
2. Proxy in front of both servers. Keeps their bugs, needs Docker or Node, and tools overlap.
3. Use one as is. Neither has a summary, chapter-split text, or the other's tools.

## Measured on 2026-12-25

- A 1 hour talk: 197,832 characters in the PyPI format, 64,352 as plain text.
- yt-mcp-server defaults to English: a Turkish video that has Turkish captions returned "not found".
- `videos?view=0&sort=p` returned the same order as the date order.

## Left to the builder

Internal structure, wording of headers, cache file format.
