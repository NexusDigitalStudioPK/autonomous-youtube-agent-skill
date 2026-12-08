"""Shared paths, validation, logging, and subprocess helpers."""
from __future__ import annotations
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.getenv("OUTPUT_DIR", "outputs"))
if not OUTPUT.is_absolute():
    OUTPUT = ROOT / OUTPUT
LOG_DIR = OUTPUT / "logs"

def configure_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("autonomous_youtube")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        fh = logging.FileHandler(LOG_DIR / "pipeline.log", encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger

def load_script(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_absolute():
        p = Path.cwd() / p
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read valid JSON script at {p}: {exc}") from exc
    validate_script(data)
    return data

def validate_script(data: Any) -> None:
    if not isinstance(data, dict):
        raise ValueError("Script root must be a JSON object.")
    for key in ("title", "description", "scenes"):
        if key not in data:
            raise ValueError(f"Missing required script field: {key}")
    if not isinstance(data["title"], str) or not data["title"].strip():
        raise ValueError("title must be a non-empty string.")
    if len(data["title"]) > 100:
        raise ValueError("YouTube title must be 100 characters or fewer.")
    if not isinstance(data["description"], str):
        raise ValueError("description must be a string.")
    scenes = data["scenes"]
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("scenes must be a non-empty array.")
    seen: set[str] = set()
    for i, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {i} must be an object.")
        for key in ("id", "heading", "narration"):
            if not isinstance(scene.get(key), str) or not scene[key].strip():
                raise ValueError(f"Scene {i} requires non-empty {key}.")
        if scene["id"] in seen:
            raise ValueError(f"Duplicate scene id: {scene['id']}")
        seen.add(scene["id"])
        if len(scene["narration"]) > 10000:
            raise ValueError(f"Scene {scene['id']} narration is too long.")
    privacy = data.get("privacy_status", "private")
    if privacy not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status must be private, unlisted, or public.")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
        raise ValueError("tags must be an array of strings.")
    if len(tags) > 500:
        raise ValueError("Too many tags.")

def run_command(args: list[str], logger: logging.Logger | None = None) -> subprocess.CompletedProcess[str]:
    if logger:
        logger.info("COMMAND %s", " ".join(args))
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if logger and result.stdout.strip():
        logger.info("STDOUT %s", result.stdout.strip()[-4000:])
    if logger and result.stderr.strip():
        logger.info("STDERR %s", result.stderr.strip()[-8000:])
    if result.returncode:
        raise RuntimeError(
            f"Command failed (exit {result.returncode}): {' '.join(args)}\n"
            f"STDOUT:\n{result.stdout[-4000:]}\nSTDERR:\n{result.stderr[-8000:]}"
        )
    return result

def ffprobe_duration(path: Path) -> float:
    result = run_command([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ])
    return float(result.stdout.strip())

def safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return value[:80] or "scene"
