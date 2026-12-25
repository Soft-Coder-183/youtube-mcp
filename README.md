# YouTube MCP

Lets AI agents that cannot watch YouTube find, read and summarize videos. One local MCP server, 14 tools, no API key needed
except for `get_summary`.

Paste a YouTube link into the chat, or ask for research on a topic: the agent searches, reads and links to the moment.

| Group | Tools |
|---|---|
| Read | `get_transcript`, `get_summary`, `search_transcript`, `get_playlist_transcripts` |
| Discover | `search_videos`, `search_channel_transcripts`, `get_channel_videos`, `get_channel_info` |
| Detail | `get_video_info`, `get_video_chapters`, `get_comments`, `get_video_frame` |
| Subtitle files | `get_available_subtitles`, `get_raw_subtitles` |

- Transcripts come without timestamps and split by chapter, in the language spoken in the video. A one hour talk takes about
  a third of the text that a timestamped JSON transcript needs.
- Two ways to summarize: the `youtube-summarizer` subagent reads the transcript (no key), or Gemini watches the video
  (`get_summary`).

## Install

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. For Claude Code, one command:

```
claude mcp add --scope user youtube -- uvx --from git+https://github.com/Soft-Coder-183/youtube-mcp youtube-mcp
```

For agents that are set up with a JSON file, such as Antigravity:

```json
{"mcpServers": {"youtube": {"command": "uvx", "args": ["--from", "git+https://github.com/Soft-Coder-183/youtube-mcp", "youtube-mcp"]}}}
```

Then restart the agent and paste a YouTube link. The first start downloads the server and can take a minute; if the agent
gives up waiting, restart it once more. Tested on Windows; macOS and Linux should work the same but are untested.

- **No API key** is needed, except your own Gemini key for `get_summary`.
- **ffmpeg** on PATH is needed only for `get_video_frame`.
- **Update**, for example when videos stop opening (close the agents first):

  ```
  uvx --refresh --from git+https://github.com/Soft-Coder-183/youtube-mcp yt-dlp --version
  ```

### Where the Gemini key goes

Only `get_summary` needs it. Create a key at <https://aistudio.google.com/apikey> and store it as an environment variable
named `GEMINI_API_KEY` on your own computer. Do not write it into this project or into a file you share.

- **Windows:** Start menu > "Edit environment variables for your account" > New > name `GEMINI_API_KEY`, value: your key.
- **macOS, Linux:** add `export GEMINI_API_KEY="your key"` to `~/.zshrc` or `~/.bashrc`, and start the agent from a terminal.

Then close the agent completely and open it again: a running program does not see a new variable.

The Claude Code subagent, Codex, and working on the code: [BUILD.md](BUILD.md).

Built from ideas and code of two MIT licensed projects:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

License: [MIT](LICENSE).
