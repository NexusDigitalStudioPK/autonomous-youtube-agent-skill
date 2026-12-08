# Autonomous YouTube Publisher

A local-first Agent Skill and Python pipeline that turns a structured scene script into narrated, captioned 1080p video and can publish it through the official YouTube Data API. It includes a stdio MCP server for agent clients.

**Important:** this project automates production steps; it does not guarantee copyright clearance, monetization, views, or policy compliance. Review every script, visual, caption, and upload before making a video public.

## Requirements

- Python 3.10 or newer
- FFmpeg and ffprobe installed and available on PATH
- Windows, macOS, or Linux
- Internet access for Edge TTS and optional Pexels downloads
- Google OAuth desktop credentials only if you want to upload to YouTube
- Pexels API key is optional; Pillow-generated scene cards are used when unavailable

## 1. Install

### Windows (PowerShell)

```powershell
git clone https://github.com/NexusDigitalStudioPK/autonomous-youtube-agent-skill.git
cd autonomous-youtube-agent-skill
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Install FFmpeg from https://ffmpeg.org/download.html and ensure both `ffmpeg` and `ffprobe` are on PATH. Open a new terminal after changing PATH.

### macOS

```bash
git clone https://github.com/NexusDigitalStudioPK/autonomous-youtube-agent-skill.git
cd autonomous-youtube-agent-skill
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
brew install ffmpeg
```

### Linux (Debian/Ubuntu)

```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-pip
git clone https://github.com/NexusDigitalStudioPK/autonomous-youtube-agent-skill.git
cd autonomous-youtube-agent-skill
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 2. Configure environment

Copy `.env.example` to `.env`. Add a Pexels key only if you want stock media search. Keep secrets private.

```bash
cp .env.example .env
```

Windows PowerShell: `Copy-Item .env.example .env`.

## 3. Create YouTube OAuth credentials (optional, upload only)

1. Open the Google Cloud Console: https://console.cloud.google.com/
2. Create/select a project and enable **YouTube Data API v3**.
3. Configure the OAuth consent screen. Add your Google account as a test user while the app is in Testing.
4. Create an OAuth Client ID of type **Desktop app**.
5. Download the JSON and save it in the repository root as `client_secrets.json`.
6. Run:

```bash
python -m src.youtube_auth
```

Complete the browser consent flow. The resulting `token.json` is local and ignored by Git. The app requests `youtube.upload` and `youtube.force-ssl` so it can upload videos, thumbnails, and captions. Revoke access at https://myaccount.google.com/permissions.

Google may show an unverified-app warning during testing. Only continue if you created the OAuth client and understand the permissions. Do not publish client secrets or tokens. Uploads from unverified OAuth projects may be restricted to private visibility by Google; check the current Google/YouTube developer requirements before production use.

## 4. Prepare a script

Create `script.json`:

```json
{
  "title": "How the Night Sky Changes",
  "description": "A short narrated astronomy explainer.",
  "tags": ["astronomy", "science", "education"],
  "privacy_status": "private",
  "category_id": "27",
  "language": "en",
  "scenes": [
    {
      "id": "scene-01",
      "heading": "Look Up",
      "narration": "Every clear night, the sky offers a changing map above us.",
      "visual_query": "starry night sky over mountains, wide cinematic landscape"
    },
    {
      "id": "scene-02",
      "heading": "A Moving View",
      "narration": "As Earth rotates, stars appear to travel slowly across the darkness.",
      "visual_query": "long exposure star trails above a mountain horizon"
    }
  ]
}
```

Supported privacy values: `private`, `unlisted`, `public`. Default is `private`. Use accurate, non-misleading titles, descriptions, and tags.

## 5. Run

Local render only:

```bash
python -m src.preflight
python -m src.pipeline --script-json script.json --skip-upload
```

Render and upload:

```bash
python -m src.preflight --require-youtube
python -m src.pipeline --script-json script.json
```

Outputs are written to `outputs/`: final MP4, thumbnail, subtitles, manifest, downloaded/cached media, and logs. Review them before sharing. The pipeline uses finite retries (default 3; maximum 5).

## 6. Install the Agent Skill

The root `SKILL.md` follows the Agent Skills convention. Copy the repository folder into the skills directory supported by your agent, or add the repository as a local skill path in that agent's settings.

Common patterns (paths vary by version/client):
- **Claude Code:** place the folder under `.claude/skills/autonomous-youtube-publisher/` in a project or your user skills directory.
- **Cursor:** add the skill folder to project rules/skills according to the installed Cursor version.
- **Codex:** add the skill folder to the configured skills directory (often `$CODEX_HOME/skills/`).
- **Windsurf / Cline:** add `SKILL.md` to the agent's supported rules/skills location or configure it as project instructions.

Do not assume a path is universal; check the agent's current documentation. The MCP server is a separate integration and is not required for direct CLI use.

## 7. MCP server

Install dependencies, then start:

```bash
python -m mcp_server.server
```

Configure your MCP client to launch that command from this repository with the virtual environment's Python. Example generic stdio configuration:

```json
{
  "mcpServers": {
    "autonomous-youtube-publisher": {
      "command": "/absolute/path/to/repo/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/repo"
    }
  }
}
```

On Windows, use `.venv\\Scripts\\python.exe`. Available tools: `preflight_check`, `run_autonomous_pipeline`, `generate_voiceover_step`, `assemble_video_step`, and `upload_youtube_step`.

## Media, originality, and privacy

- Use original scripts and visuals or assets you have permission to use.
- Pexels media is subject to the Pexels license and terms; keep attribution where required and do not imply exclusivity.
- Never rip another creator's YouTube video, music, or footage without permission.
- Review factual claims and source material. The software does not fact-check narration.
- YouTube may require disclosure for realistic altered or synthetic content. Follow current platform guidance.
- Keep OAuth credentials, API keys, generated private media, and user data out of version control.
- Treat public upload as an irreversible external action until you change the video's visibility. Private is the default.

## Troubleshooting

- `ffmpeg not found`: install FFmpeg and reopen the terminal.
- TTS network errors: retry later; the pipeline will stop after the configured retries.
- No Pexels assets: check `PEXELS_API_KEY` or continue with generated scene cards.
- OAuth invalid/expired: run `python -m src.youtube_auth` again.
- Upload quota/permission errors: inspect the exact API response in `outputs/logs/pipeline.log`; correct the Google Cloud project or wait for quota reset.
