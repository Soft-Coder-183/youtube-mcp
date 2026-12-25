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

Install and connect: [BUILD.md](BUILD.md). Built from ideas and code of two MIT licensed projects:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

License: [MIT](LICENSE).
