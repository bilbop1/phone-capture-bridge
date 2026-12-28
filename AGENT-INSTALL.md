# Install and verify

Do the setup yourself in this checkout. Preserve any existing settings.


## Prerequisites

1. Find Python 3.11 or newer. Try `py -3` on Windows or `python3` on Unix if `python` fails. Create an environment with `python -m venv .venv`. Use its interpreter for every remaining Python command. On Windows use `.venv/Scripts/python.exe`. On Unix use `.venv/bin/python`.

## Install

2. Run `python -m pip install "pytest>=8,<10"`. Check `ffmpeg -version`, `ffprobe -version` and confirm `ffmpeg -encoders` lists libx264. Search installed tools first. Prepend the correct bin directory to the session PATH. If missing, use a trusted package manager within granted permissions (brew install ffmpeg, apt install ffmpeg or winget install Gyan.FFmpeg). Recheck both binaries. Locate adb in Android SDK platform-tools. Install Android SDK Platform-Tools through SDK Manager if needed. Never launch adb during setup.
3. Run `python -c "from pathlib import Path as P; p=P('bridge.json'); p.exists() or p.write_bytes(P('bridge.example.json').read_bytes())"`. Repeat for launcher/links.example.json to launcher/links.json. Leave the endpoint blank. Tell the owner that the first import copies the whole camera folder unless they pass `--since`. Set absolute executable paths in bridge.json if PATH lookup fails. Run python bridge.py doctor. It checks paths only.

## Verify

4. Run `python -m pytest -q`. The suite uses a fake transport and real synthetic media. Serve only launcher/ on an unused loopback port with python -m http.server 0 --bind 127.0.0.1 --directory launcher. Fetch /, /links.json, /app.webmanifest and /links.js. Confirm HTTP 200 and valid JSON where applicable. Stop that server.

## Recovery

5. Repair failures and rerun the full suite. Check `git status --short`. Keep local files out of commits. Report versions, test totals, HTTP results and any skipped checks. A missing tool or failed test means setup is incomplete.
