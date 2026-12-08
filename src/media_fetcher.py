"""Fetch licensed Pexels assets or generate local visual cards."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlparse
import requests
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from .common import ROOT, OUTPUT, configure_logging

PEXELS = "https://api.pexels.com"

def font(size: int):
    for candidate in ("DejaVuSans-Bold.ttf", "Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()

def make_card(scene: dict, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1920, 1080), (13, 18, 32))
    draw = ImageDraw.Draw(img)
    # Subtle geometric bands keep fallback assets visually intentional.
    draw.ellipse((1250, -250, 2150, 650), fill=(31, 45, 78))
    draw.ellipse((-300, 720, 700, 1720), fill=(30, 37, 65))
    draw.rectangle((110, 130, 118, 950), fill=(92, 116, 255))
    heading = scene.get("heading", "Scene")
    query = scene.get("visual_query", "")
    draw.text((170, 360), heading[:100], font=font(76), fill=(248, 250, 255))
    # Keep generated cards free of untrusted long narration text.
    draw.text((175, 480), query[:110], font=font(32), fill=(177, 190, 220))
    draw.text((175, 940), "AUTONOMOUS YOUTUBE PUBLISHER", font=font(22), fill=(120, 140, 180))
    img.save(path, quality=92)

def download(url: str, path: Path):
    if urlparse(url).scheme != "https":
        raise ValueError("Refusing non-HTTPS media URL.")
    response = requests.get(url, timeout=45, stream=True)
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if not content_type.startswith(("video/", "image/")):
        raise ValueError(f"Unexpected media content type: {content_type}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        for chunk in response.iter_content(1024 * 256):
            if chunk:
                handle.write(chunk)
    if path.stat().st_size < 1024:
        path.unlink(missing_ok=True)
        raise ValueError("Downloaded media is unexpectedly small.")

def pexels_asset(query: str, key: str, cache: Path):
    headers = {"Authorization": key}
    response = requests.get(f"{PEXELS}/videos/search", headers=headers,
                            params={"query": query, "orientation": "landscape", "size": "large", "per_page": 8},
                            timeout=30)
    if response.status_code == 429:
        raise requests.HTTPError("Pexels rate limit (429).", response=response)
    response.raise_for_status()
    videos = response.json().get("videos", [])
    candidates = []
    for video in videos:
        for item in video.get("video_files", []):
            if item.get("link") and item.get("width", 0) >= 1280 and item.get("height", 0) >= 720:
                candidates.append((item.get("width", 0) * item.get("height", 0), item["link"]))
    if candidates:
        _, url = max(candidates, key=lambda x: x[0])
        ext = ".mp4"
    else:
        photo = requests.get(f"{PEXELS}/v1/search", headers=headers,
                             params={"query": query, "orientation": "landscape", "per_page": 8},
                             timeout=30)
        if photo.status_code == 429:
            raise requests.HTTPError("Pexels rate limit (429).", response=photo)
        photo.raise_for_status()
        photos = photo.json().get("photos", [])
        if not photos:
            return None
        url = max((p.get("src", {}).get("large2x") or p.get("src", {}).get("large") for p in photos),
                  key=lambda x: bool(x), default=None)
        if not url:
            return None
        ext = ".jpg"
    digest = hashlib.sha256(url.encode()).hexdigest()[:20]
    target = cache / f"{digest}{ext}"
    if not target.exists():
        download(url, target)
    return target

def fetch(manifest_path: Path):
    load_dotenv(ROOT / ".env")
    logger = configure_logging()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    media_dir = OUTPUT / "media"
    cache = OUTPUT / "cache"
    media_dir.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    key = os.getenv("PEXELS_API_KEY", "").strip()
    for scene in manifest["scenes"]:
        query = scene.get("visual_query") or scene.get("heading") or "cinematic abstract background"
        target = None
        if key:
            try:
                target = pexels_asset(query, key, cache)
            except Exception as exc:
                logger.warning("Pexels fallback for %s: %s", scene["id"], exc)
        if target is None:
            target = media_dir / f"{scene['id']}.jpg"
            make_card(scene, target)
            scene["media_source"] = "generated_fallback_card"
        else:
            # Keep downloaded assets in the cache; manifest points to their real file.
            scene["media_source"] = "pexels"
        scene["media_path"] = str(target.resolve())
        logger.info("VISUAL %s -> %s (%s)", scene["id"], target, scene["media_source"])
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(OUTPUT / "manifest.json"))
    args = parser.parse_args()
    result = fetch(Path(args.manifest))
    print(json.dumps({"ok": True, "manifest_path": str(result)}))

if __name__ == "__main__":
    main()
