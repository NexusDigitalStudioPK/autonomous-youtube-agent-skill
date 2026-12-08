"""stdio MCP server exposing pipeline stages as tools."""
from __future__ import annotations
import asyncio
import json
import tempfile
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from src.common import OUTPUT, configure_logging, validate_script
from src.preflight import check
from src.voiceover import generate
from src.media_fetcher import fetch
from src.assemble_video import assemble
from src.youtube_uploader import upload

mcp = FastMCP("autonomous-youtube-publisher")

@mcp.tool()
def preflight_check(require_youtube: bool = False) -> str:
    """Check Python dependencies, FFmpeg, output permissions, and optional OAuth readiness."""
    result = check()
    if require_youtube:
        result["ok"] = result["ok"] and result["checks"]["youtube_oauth"]["ok"]
    return json.dumps(result, indent=2)

@mcp.tool()
def run_autonomous_pipeline(script_json_str: str, skip_upload: bool = False) -> str:
    """Run the complete script-to-video pipeline. Uploads only when skip_upload is false and OAuth is configured."""
    from src.pipeline import run
    validate_script(json.loads(script_json_str))
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as handle:
        handle.write(script_json_str)
        path = Path(handle.name)
    try:
        return json.dumps(run(str(path), skip_upload=skip_upload, max_retries=3), indent=2)
    finally:
        path.unlink(missing_ok=True)

@mcp.tool()
def generate_voiceover_step(script_json_str: str) -> str:
    """Generate scene audio, word-level subtitles, and a production manifest."""
    script = json.loads(script_json_str)
    validate_script(script)
    path = asyncio.run(generate(script, OUTPUT))
    return json.dumps({"manifest_path": str(path)}, indent=2)

@mcp.tool()
def assemble_video_step(manifest_path: str) -> str:
    """Fetch visuals and assemble final MP4 and thumbnail from an existing voiceover manifest."""
    path = Path(manifest_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    fetch(path)
    video, thumbnail = assemble(path, OUTPUT)
    return json.dumps({"video_path":str(video),"thumbnail_path":str(thumbnail)}, indent=2)

@mcp.tool()
def upload_youtube_step(video_path: str, title: str, description: str, tags: list[str],
                        srt_path: str = "", thumbnail_path: str = "",
                        privacy_status: str = "private") -> str:
    """Upload a rendered MP4 to YouTube using the locally authorized OAuth account."""
    if privacy_status not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status must be private, unlisted, or public.")
    manifest = {
        "title": title, "description": description, "tags": tags,
        "privacy_status": privacy_status, "category_id": "27",
        "language": "en", "chapters": []
    }
    result = upload(Path(video_path), manifest,
                    Path(srt_path) if srt_path else None,
                    Path(thumbnail_path) if thumbnail_path else None)
    return json.dumps(result, indent=2)

if __name__ == "__main__":
    configure_logging()
    mcp.run(transport="stdio")
