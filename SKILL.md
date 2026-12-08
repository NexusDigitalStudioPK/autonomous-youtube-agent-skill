---
name: autonomous-youtube-publisher
description: Create narrated, captioned 16:9 YouTube videos from a structured scene script, source visuals, assemble and optionally publish through the official YouTube Data API. Use when the user asks to produce or upload a YouTube video.
---

# Autonomous YouTube Publisher

Operate as a deterministic production pipeline. Do not narrate routine steps or ask for approval between stages. Do not claim an upload succeeded until the API returns a video ID and URL. Respect copyright, platform policies, and the user's selected privacy setting.

## State machine

Run these states in order, never skipping a required stage:

`STATE_SCRIPT -> STATE_VOICEOVER -> STATE_VISUALS_AND_VIDEO -> STATE_YOUTUBE_UPLOAD -> STATE_DONE`

When `--skip-upload` is set, transition from `STATE_VISUALS_AND_VIDEO` directly to `STATE_DONE`.

## Required inputs

A UTF-8 JSON file matching this schema:

```json
{
  "title": "A concise video title",
  "description": "Video description",
  "tags": ["education", "explainer"],
  "privacy_status": "private",
  "category_id": "27",
  "language": "en",
  "scenes": [
    {
      "id": "scene-01",
      "heading": "Opening",
      "narration": "The spoken narration for this scene.",
      "visual_query": "cinematic night city skyline, wide landscape"
    }
  ]
}
```

Every scene must have a unique id, non-empty narration, and heading. The script must contain at least one scene. Treat user-provided claims as unverified; do not fabricate sources, quotes, statistics, or footage provenance.

## Execution protocol

1. Run `python -m src.preflight`. Resolve every reported error before production. Pexels and Google OAuth are optional for local-only runs; Google credentials are required for publishing.
2. Validate the script and enter `STATE_SCRIPT`.
3. Enter `STATE_VOICEOVER`: run `python -m src.voiceover --script-json path/to/script.json`. Verify the generated manifest, scene audio, subtitle file, and measured durations.
4. Enter `STATE_VISUALS_AND_VIDEO`: run `python -m src.media_fetcher --manifest outputs/manifest.json`, then `python -m src.assemble_video --manifest outputs/manifest.json`. Inspect stderr and verify `outputs/final_video.mp4` and `outputs/thumbnail.jpg` exist and are non-empty.
5. If publishing, enter `STATE_YOUTUBE_UPLOAD`: run `python -m src.youtube_uploader --video outputs/final_video.mp4 --manifest outputs/manifest.json`. The user must have completed OAuth using `python -m src.youtube_auth`. Upload privacy defaults to private unless the script explicitly specifies another valid setting.
6. Enter `STATE_DONE` only after local artifact verification or a successful API upload. Report the video ID, watch URL, Studio URL, privacy status, and local artifact paths when available.

## Retries and recovery

- Retry a failed stage up to `--max-retries` times (default 3, maximum 5). Never create an infinite loop.
- Capture the exact command, exit code, stdout, and stderr in `outputs/logs/pipeline.log`.
- Diagnose the actual error before retrying. Repair only recoverable conditions (missing dependency, malformed input, transient network failure, expired OAuth token).
- For missing Pexels credentials, no matching media, or Pexels rate limits, use the built-in Pillow visual-card fallback. Never fabricate a downloaded asset.
- For edge-tts/network errors, retry three times with backoff. If it still fails, stop with the exact error; do not silently substitute an unrelated voice.
- For OAuth errors, stop and instruct the user to re-run `python -m src.youtube_auth`. Never ask for passwords or tokens in chat.
- Never retry a permanent validation, permission, quota, copyright, or policy error without a meaningful user-side correction.
- On exhausted retries, stop and return the last error plus the relevant log path. Do not claim completion.

## Direct command

```bash
python -m src.pipeline --script-json path/to/script.json --max-retries 3
```

Use `--skip-upload` to render locally without YouTube credentials.

## MCP

Start the stdio server with:

```bash
python -m mcp_server.server
```

Use `preflight_check` first, then `run_autonomous_pipeline` with the complete JSON script string. Individual tools are available for voiceover, assembly, and upload. Do not call upload unless the user requested publishing and OAuth is ready.

## Safety and publishing rules

- Use only media the user owns, has licensed, or is permitted to use. Pexels assets remain subject to Pexels' license and terms; do not represent them as exclusive or user-owned.
- Do not download or reuse copyrighted YouTube videos, music, or other creators' work without permission.
- Do not generate deceptive synthetic depictions, impersonations, or misleading metadata. Disclose realistic altered/synthetic content when YouTube requires it.
- Do not promise views, monetization, copyright clearance, or compliance.
- Publishing is an external action. Use the privacy status explicitly specified by the script; default to private. The OAuth flow grants the account holder control and can be revoked in Google Account settings.
- Keep `client_secrets.json`, `token.json`, API keys, and generated private content out of Git.