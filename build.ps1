# Installs the dependencies, runs the tests and prints the command that starts the server.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed. Close the agents that use the server and try again." }
uv run pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
Write-Host "`nReady. Start command for agents:`n`"$PSScriptRoot\.venv\Scripts\python.exe`" -I -m youtube_mcp"
