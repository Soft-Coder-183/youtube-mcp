# Build and connect

This is the setup from a copy of the code, for working on it. To only use the server, take the one command in
[README.md](README.md#install).

Needs [uv](https://docs.astral.sh/uv/) and, for `get_video_frame`, ffmpeg on PATH.

```powershell
.\build.ps1
```

This installs everything into `.venv`, runs the tests and prints the start command. There is nothing to keep running: each
agent starts the server itself and stops it when it closes.

## Connect

Replace `<project>` with the full path of this folder.

**Claude Code**

```powershell
claude mcp add --scope user youtube -- "<project>\.venv\Scripts\python.exe" -I -m youtube_mcp
```

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\agents" | Out-Null; Copy-Item agents\youtube-summarizer.md "$HOME\.claude\agents\"
```

**Codex**, in `~/.codex/config.toml`:

```toml
[mcp_servers.youtube]
command = '<project>\.venv\Scripts\python.exe'
args = ["-I", "-m", "youtube_mcp"]
env_vars = ["GEMINI_API_KEY"]
startup_timeout_sec = 60
tool_timeout_sec = 180
```

**Antigravity**, in `~/.gemini/config/mcp_config.json`:

```json
{"mcpServers": {"youtube": {"command": "<project>\\.venv\\Scripts\\python.exe", "args": ["-I", "-m", "youtube_mcp"]}}}
```

Start the agent again after connecting.

## Gemini key (only for `get_summary`)

Create a key at <https://aistudio.google.com/apikey>. In Windows, open "Edit environment variables for your account", add
`GEMINI_API_KEY`, then restart the agents. `YOUTUBE_MCP_GEMINI_MODEL` changes the model (default `gemini-helium`).

## When YouTube changes and videos stop opening

Close the agents, update yt-dlp, and check with real requests:

```powershell
uv lock --upgrade-package yt-dlp; uv sync; uv run pytest -m live
```
