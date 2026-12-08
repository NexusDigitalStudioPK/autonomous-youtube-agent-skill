"""Run the complete finite-retry production state machine."""
from __future__ import annotations
import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path
from dotenv import load_dotenv
from .common import ROOT, OUTPUT, configure_logging, load_script
from .preflight import check
from .voiceover import generate as generate_voiceover
from .media_fetcher import fetch as fetch_visuals
from .assemble_video import assemble
from .youtube_uploader import upload

STATES = ("STATE_SCRIPT", "STATE_VOICEOVER", "STATE_VISUALS_AND_VIDEO", "STATE_YOUTUBE_UPLOAD", "STATE_DONE")

def retry_stage(name, function, retries: int, logger):
    last = None
    for attempt in range(1, retries + 1):
        try:
            logger.info("%s attempt %d/%d", name, attempt, retries)
            return function()
        except Exception as exc:
            last = exc
            logger.exception("%s failed on attempt %d/%d", name, attempt, retries)
            if attempt < retries:
                time.sleep(min(20, attempt * 2))
    raise RuntimeError(f"{name} exhausted {retries} attempts. Last error: {last}. Full log: {OUTPUT / 'logs' / 'pipeline.log'}") from last

def run(script_json: str, skip_upload: bool = False, max_retries: int = 3):
    if not 1 <= max_retries <= 5:
        raise ValueError("--max-retries must be between 1 and 5.")
    load_dotenv(ROOT / ".env")
    logger = configure_logging()
    logger.info("PIPELINE_START state=%s", STATES[0])
    health = check()
    if not health["ok"]:
        failures = {k:v for k,v in health["checks"].items() if not v.get("ok") and k not in {"pexels","youtube_oauth"}}
        raise RuntimeError(f"Preflight failed: {json.dumps(failures)}")
    if not skip_upload and not health["checks"]["youtube_oauth"]["ok"]:
        raise RuntimeError("YouTube OAuth is not ready. Run python -m src.youtube_auth or use --skip-upload.")
    script = retry_stage("STATE_SCRIPT", lambda: load_script(script_json), 1, logger)
    logger.info("STATE_VOICEOVER")
    manifest_path = retry_stage("voiceover", lambda: asyncio.run(generate_voiceover(script, OUTPUT)), max_retries, logger)
    logger.info("STATE_VISUALS_AND_VIDEO")
    retry_stage("visuals", lambda: fetch_visuals(manifest_path), max_retries, logger)
    video_path, thumb_path = retry_stage("assembly", lambda: assemble(manifest_path, OUTPUT), max_retries, logger)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    result = {
        "status": "rendered", "video_path": str(video_path.resolve()),
        "thumbnail_path": str(thumb_path.resolve()),
        "captions_path": manifest["captions_path"],
        "manifest_path": str(manifest_path.resolve())
    }
    if not skip_upload:
        logger.info("STATE_YOUTUBE_UPLOAD")
        # Publishing is an external side effect. The uploader resumes its own
        # chunked session; do not restart videos.insert after an ambiguous error.
        result.update(upload(video_path, manifest, Path(manifest["captions_path"]), thumb_path))
    logger.info("STATE_DONE %s", json.dumps(result))
    return result

def main():
    parser = argparse.ArgumentParser(description="Autonomous narrated YouTube video pipeline.")
    parser.add_argument("--script-json", required=True)
    parser.add_argument("--skip-upload", action="store_true")
    parser.add_argument("--max-retries", type=int, default=3)
    args = parser.parse_args()
    try:
        result = run(args.script_json, args.skip_upload, args.max_retries)
        print(json.dumps(result, indent=2))
    except Exception as exc:
        logger = logging.getLogger("autonomous_youtube")
        if logger.handlers:
            logger.exception("PIPELINE_ABORTED")
        print(json.dumps({"status":"failed","error":str(exc),"log_path":str(OUTPUT / "logs" / "pipeline.log")}, indent=2), file=sys.stderr)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
