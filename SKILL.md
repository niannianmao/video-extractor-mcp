---
name: video-extractor
description: Extract watermark-free direct video URLs, metadata, and local MP4 files from short-video links or share texts (Douyin, TikTok, Bilibili, Kuaishou, Xiaohongshu, WeChat Channels) via MCP tools or CLI.
---

# Video Extractor Skill

Use this skill whenever the user gives you a short-video link or raw share text (including Chinese share copy such as Douyin/Xiaohongshu/Bilibili/Kuaishou share strings) and wants to:
- Inspect video metadata (title, author, duration, cover, direct video URL)
- Download the video to a local file for further processing or archiving

## Preferred Interface

### Option A: MCP Tools (Preferred if `video-extractor-mcp` server is connected)
1. Call `parse_video(url="<raw url or share text>")` when you only need metadata or the direct URL.
2. Call `download_video(url="<raw url or share text>", filename=None, output_dir=None)` when you need a playable local file, or when `parse_video` returned `need_merge: true` (e.g. Bilibili DASH streams).
3. Call `list_platforms()` to check supported platforms and notes.

### Option B: CLI (For coding agents with terminal access)
All commands emit pure JSON to `stdout` on success (exit code `0`) and JSON error payloads to `stderr` on failure (exit code `1`).

```bash
# Parse metadata and direct URL (no download)
video-extract parse "<url-or-share-text>"

# Download video to local disk (auto-merges DASH audio+video with ffmpeg)
video-extract download "<url-or-share-text>" --output-dir ./downloads

# List supported platforms
video-extract platforms
```

If running directly from a cloned repo without installing the package:
```bash
python -m app.cli parse "<url-or-share-text>"
python -m app.cli download "<url-or-share-text>"
```

## Decision Rules for Agents

1. **Pass the raw share text directly**: Do not manually strip Chinese share copy; the parser extracts the first valid URL automatically.
2. **Handle `need_merge: true`**: Platforms like Bilibili separate video and audio into DASH streams. Never give the user only `video_url` as a complete video when `need_merge` is `true` — call `download_video` / `video-extract download` so `ffmpeg` merges both streams into a complete MP4.
3. **Act on structured `error_code`**:
   - `INVALID_URL`: Ask the user to provide a valid http/https video link or share text.
   - `COOKIE_REQUIRED`: Inform the user that this platform/content requires a Netscape `cookies.txt` configured via `COOKIEFILE` in `.env`.
   - `FILE_TOO_LARGE`: Inform the user that the video exceeds `MAX_VIDEO_SIZE_MB`.
   - `FFMPEG_MISSING`: Warn the user that `ffmpeg` is not installed, so DASH audio+video merging is unavailable.
   - `NETWORK_ERROR`: Suggest retrying or configuring `HTTPS_PROXY` (especially for TikTok).
   - `UNSUPPORTED_PLATFORM`: Call `list_platforms` and inform the user which platforms are supported.
4. **Respect copyright & terms**: Only extract videos the user is authorized to access.
