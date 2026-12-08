"""Resumable upload to YouTube using the official Google API client."""
from __future__ import annotations
import argparse
import json
import os
import random
import time
from pathlib import Path
from dotenv import load_dotenv
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from .common import ROOT, OUTPUT, configure_logging

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.force-ssl"]

def youtube_service():
    token = ROOT / "token.json"
    if not token.is_file():
        raise FileNotFoundError("No token.json. Run: python -m src.youtube_auth")
    creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token.write_text(creds.to_json(), encoding="utf-8")
    if not creds.valid:
        raise RuntimeError("YouTube OAuth token is invalid. Run python -m src.youtube_auth again.")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)

def upload(video_path: Path, manifest: dict, captions_path: Path | None, thumbnail_path: Path | None):
    logger = configure_logging()
    load_dotenv(ROOT / ".env")
    if not video_path.is_file() or video_path.stat().st_size == 0:
        raise FileNotFoundError(f"Video does not exist or is empty: {video_path}")
    service = youtube_service()
    description = manifest.get("description", "")
    chapters = manifest.get("chapters", [])
    if chapters:
        description = (description.rstrip() + "\n\nChapters\n" + "\n".join(chapters)).strip()
    body = {"snippet": {
        "title": manifest["title"][:100],
        "description": description[:5000],
        "tags": manifest.get("tags", [])[:500],
        "categoryId": str(manifest.get("category_id", os.getenv("YOUTUBE_CATEGORY_ID", "27"))),
        "defaultLanguage": manifest.get("language", "en")
    }, "status": {
        "privacyStatus": manifest.get("privacy_status", os.getenv("YOUTUBE_PRIVACY_STATUS", "private")),
        "selfDeclaredMadeForKids": False
    }}
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                logger.info("UPLOAD_PROGRESS %.1f%%", status.progress() * 100)
        except HttpError as exc:
            code = getattr(exc.resp, "status", 0)
            if code in (400, 401, 403, 404):
                raise RuntimeError(f"Permanent YouTube API upload error ({code}): {exc}") from exc
            logger.exception("Transient upload error; resumable request will be retried")
            time.sleep(min(60, 2 ** random.randint(1, 5)))
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError(f"YouTube returned no video id: {response}")
    # Optional thumbnail and caption upload. Failures are reported, not hidden.
    thumbnail_status = "not_requested"
    if thumbnail_path and thumbnail_path.is_file():
        service.thumbnails().set(videoId=video_id,
            media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg")).execute()
        thumbnail_status = "uploaded"
    caption_status = "not_requested"
    if captions_path and captions_path.is_file():
        service.captions().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": manifest.get("language", "en"),
                              "name": "English", "isDraft": False}},
            media_body=MediaFileUpload(str(captions_path), mimetype="application/octet-stream")
        ).execute()
        caption_status = "uploaded"
    result = {
        "status": "uploaded", "video_id": video_id,
        "youtube_url": f"https://www.youtube.com/watch?v={video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "privacy_status": body["status"]["privacyStatus"],
        "thumbnail_status": thumbnail_status, "captions_status": caption_status
    }
    (OUTPUT / "upload_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    logger.info("UPLOAD_SUCCESS %s", json.dumps(result))
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default=str(OUTPUT / "final_video.mp4"))
    parser.add_argument("--manifest", default=str(OUTPUT / "manifest.json"))
    parser.add_argument("--captions")
    parser.add_argument("--thumbnail")
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    captions = Path(args.captions) if args.captions else Path(manifest["captions_path"])
    thumb = Path(args.thumbnail) if args.thumbnail else OUTPUT / "thumbnail.jpg"
    result = upload(Path(args.video), manifest, captions, thumb)
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
