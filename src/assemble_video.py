"""Assemble 1080p narrated video and a 720p thumbnail using FFmpeg."""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .common import OUTPUT, configure_logging, run_command, safe_filename

def get_font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()

def create_thumbnail(manifest: dict, destination: Path):
    first = manifest["scenes"][0]
    media = Path(first["media_path"])
    frame_path = destination.with_name("thumbnail_source.jpg")
    source_path = media
    if media.suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}:
        # Extract an actual frame from video assets instead of producing a blank thumbnail.
        result = subprocess.run(
            ["ffmpeg", "-y", "-ss", "1", "-i", str(media), "-frames:v", "1",
             "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
             str(frame_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if result.returncode == 0 and frame_path.is_file():
            source_path = frame_path
    try:
        with Image.open(source_path) as source:
            image = source.convert("RGB")
            image.thumbnail((1280, 720))
            canvas = Image.new("RGB", (1280, 720), (10, 14, 25))
            canvas.paste(image, ((1280-image.width)//2, (720-image.height)//2))
    except Exception:
        canvas = Image.new("RGB", (1280, 720), (10, 14, 25))
    finally:
        frame_path.unlink(missing_ok=True)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle((0, 430, 1280, 720), fill=(0, 0, 0, 175))
    title = manifest["title"]
    words, lines, line = title.split(), [], ""
    for word in words:
        test = (line + " " + word).strip()
        if draw.textbbox((0, 0), test, font=get_font(62))[2] > 1120 and line:
            lines.append(line)
            line = word
        else:
            line = test
    if line:
        lines.append(line)
    y = 470
    for text in lines[:3]:
        draw.text((70, y), text, font=get_font(62), fill=(255,255,255), stroke_width=2, stroke_fill=(0,0,0))
        y += 78
    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(destination, quality=92)

def assemble(manifest_path: Path, output_dir: Path = OUTPUT):
    logger = configure_logging()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    work = output_dir / "scenes"
    work.mkdir(parents=True, exist_ok=True)
    scene_files = []
    for index, scene in enumerate(manifest["scenes"], 1):
        visual = Path(scene.get("media_path", ""))
        audio = Path(scene["audio_path"])
        duration = float(scene["audio_duration"])
        if not visual.is_file() or not audio.is_file():
            raise FileNotFoundError(f"Missing visual/audio for scene {scene['id']}: {visual}, {audio}")
        output = work / f"{index:03d}_{safe_filename(scene['id'])}.mp4"
        if visual.suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}:
            cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(visual), "-i", str(audio),
                   "-t", f"{duration:.3f}", "-map", "0:v:0", "-map", "1:a:0",
                   "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,format=yuv420p",
                   "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                   "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", str(output)]
        else:
            vf = ("scale=2200:1238:force_original_aspect_ratio=increase,"
                  "crop=2200:1238,zoompan=z='min(zoom+0.00025,1.08)':d=1:"
                  "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30,"
                  "format=yuv420p")
            cmd = ["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", str(visual), "-i", str(audio),
                   "-t", f"{duration:.3f}", "-map", "0:v:0", "-map", "1:a:0", "-vf", vf,
                   "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                   "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", str(output)]
        run_command(cmd, logger)
        scene_files.append(output)
    concat_file = work / "concat.txt"
    concat_file.write_text("".join(f"file '{p.resolve().as_posix().replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for p in scene_files), encoding="utf-8")
    raw = output_dir / "video_without_captions.mp4"
    run_command(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                 "-c", "copy", str(raw)], logger)
    final = output_dir / "final_video.mp4"
    captions = Path(manifest["captions_path"]).resolve()
    sub_path = captions.as_posix().replace(":", r"\:")
    style = "FontName=Arial,FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=48"
    run_command(["ffmpeg", "-y", "-i", str(raw), "-vf", f"subtitles='{sub_path}':force_style='{style}'",
                 "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                 "-c:a", "copy", "-movflags", "+faststart", str(final)], logger)
    thumb = output_dir / "thumbnail.jpg"
    create_thumbnail(manifest, thumb)
    raw.unlink(missing_ok=True)
    return final, thumb

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(OUTPUT / "manifest.json"))
    parser.add_argument("--output-dir", default=str(OUTPUT))
    args = parser.parse_args()
    video, thumb = assemble(Path(args.manifest), Path(args.output_dir))
    print(json.dumps({"ok": True, "video_path": str(video), "thumbnail_path": str(thumb)}))

if __name__ == "__main__":
    main()
