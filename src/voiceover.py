"""Generate scene voiceovers and word-timed SRT using edge-tts."""
from __future__ import annotations
import argparse
import asyncio
import json
import os
import random
import time
from pathlib import Path
from dotenv import load_dotenv
import edge_tts
from .common import ROOT, OUTPUT, configure_logging, load_script, ffprobe_duration, safe_filename

def srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

async def synthesize(text: str, out_mp3: Path, voice: str, rate: str, volume: str, logger):
    last = None
    for attempt in range(1, 4):
        try:
            communicate = edge_tts.Communicate(text, voice, rate=rate, volume=volume)
            audio = bytearray()
            words = []
            async for event in communicate.stream():
                if event["type"] == "audio":
                    audio.extend(event["data"])
                elif event["type"] == "WordBoundary":
                    words.append({
                        "text": event.get("text", ""),
                        "offset": float(event.get("offset", 0)) / 10_000_000,
                        "duration": float(event.get("duration", 0)) / 10_000_000
                    })
            if not audio:
                raise RuntimeError("edge-tts returned no audio bytes.")
            out_mp3.write_bytes(audio)
            return words
        except Exception as exc:
            last = exc
            logger.exception("TTS attempt %s/3 failed", attempt)
            if attempt < 3:
                await asyncio.sleep(attempt * 2 + random.random())
    raise RuntimeError(f"edge-tts failed after 3 attempts: {last}") from last

async def generate(script: dict, out_dir: Path):
    logger = configure_logging()
    load_dotenv(ROOT / ".env")
    voice = os.getenv("TTS_VOICE", "en-US-AndrewNeural")
    rate = os.getenv("TTS_RATE", "+0%")
    volume = os.getenv("TTS_VOLUME", "+0%")
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    cursor = 0.0
    all_cues = []
    manifest_scenes = []
    for index, scene in enumerate(script["scenes"], 1):
        stem = safe_filename(scene["id"])
        audio_path = audio_dir / f"{stem}.mp3"
        word_events = await synthesize(scene["narration"], audio_path, voice, rate, volume, logger)
        duration = ffprobe_duration(audio_path)
        scene_cues = []
        # WordBoundary offsets are in 100-ns ticks and relative to the audio stream.
        for event in word_events:
            start = cursor + event["offset"]
            end = min(cursor + duration, start + max(event["duration"], 0.15))
            if event["text"].strip() and end > start:
                scene_cues.append((start, end, event["text"].strip()))
        if not scene_cues:
            scene_cues = [(cursor, cursor + duration, scene["narration"].strip())]
        manifest_scenes.append({
            **scene, "audio_path": str(audio_path), "audio_duration": duration,
            "start_time": cursor, "end_time": cursor + duration,
            "media_path": scene.get("media_path", "")
        })
        all_cues.extend(scene_cues)
        cursor += duration
        logger.info("VOICEOVER %s duration=%.3fs words=%d", scene["id"], duration, len(scene_cues))
    srt_path = out_dir / "captions.srt"
    srt_path.write_text("".join(
        f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{txt}\n\n"
        for i, (a, b, txt) in enumerate(all_cues, 1)
    ), encoding="utf-8")
    chapters = []
    elapsed = 0.0
    for scene in manifest_scenes:
        mm, ss = divmod(int(elapsed), 60)
        chapters.append(f"{mm:02}:{ss:02} {scene['heading']}")
        elapsed = scene["end_time"]
    manifest = {
        "title": script["title"], "description": script.get("description", ""),
        "tags": script.get("tags", []), "privacy_status": script.get("privacy_status", "private"),
        "category_id": str(script.get("category_id", os.getenv("YOUTUBE_CATEGORY_ID", "27"))),
        "language": script.get("language", "en"), "chapters": chapters,
        "total_duration": cursor, "captions_path": str(srt_path),
        "scenes": manifest_scenes
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--script-json", required=True)
    parser.add_argument("--output-dir", default=str(OUTPUT))
    args = parser.parse_args()
    script = load_script(args.script_json)
    path = asyncio.run(generate(script, Path(args.output_dir)))
    print(json.dumps({"ok": True, "manifest_path": str(path)}))

if __name__ == "__main__":
    main()
