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
    privacy = manifest.get("privacy_status", os.getenv("YOUTUBE_PRIVACY_STATUS", "private"))
    if privacy not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status must be private, unlisted, or public.")
    if privacy == "public" and os.getenv("YOUTUBE_PUBLIC_UPLOAD_CONFIRMATION") != "I_UNDERSTAND_PUBLIC_UPLOAD":
        raise PermissionError(
            "Public uploads require YOUTUBE_PUBLIC_UPLOAD_CONFIRMATION="
            "I_UNDERSTAND_PUBLIC_UPLOAD. Review the video and set this value explicitly."
        )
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
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": False
    }}
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    # The Google client retains the resumable session between next_chunk calls.
    # Do not restart a completed/ambiguous upload as a new videos.insert request.
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                logger.info("UPLOAD_PROGRESS %.1f%%", status.progress() * 100)
        except HttpError as exc:
            code = getattr(exc.resp, "status", 0)
            if code in (400, 401, 403, 404):
                raise RuntimeError(f"Permanent YouTube API upload error ({code}): {exc}") from exc
            logger.exception("Resumable upload request returned HTTP %s; stopping to avoid duplicate upload", code)
            raise RuntimeError(
                f"YouTube upload interrupted with HTTP {code}. Check YouTube Studio before retrying; "
                "the resumable upload may have reached YouTube. Original error: {exc}"
            ) from exc
        except Exception as exc:
            logger.exception("Resumable upload interrupted; stopping to avoid duplicate upload")
            raise RuntimeError(
                f"YouTube upload was interrupted: {exc}. Check YouTube Studio before retrying "
                "to avoid creating a duplicate video."
            ) from exc
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError(f"YouTube returned no video id: {response}")
    # The video is already published/private at this point. Optional asset errors
    # must not cause the pipeline to repeat videos.insert and create a duplicate.
    thumbnail_status = "not_requested"
    captions_status = "not_requested"
    warnings = []
    if thumbnail_path and thumbnail_path.is_file():
        try:
            service.thumbnails().set(videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg")).execute()
            thumbnail_status = "uploaded"
        except Exception as exc:
            thumbnail_status = "failed"
            warnings.append(f"Thumbnail upload failed: {exc}")
            logger.exception("Video uploaded but thumbnail upload failed")
    if captions_path and captions_path.is_file():
        try:
            service.captions().insert(
                part="snippet",
                body={"snippet": {"videoId": video_id, "language": manifest.get("language", "en"),
                                  "name": "English", "isDraft": False}},
                media_body=MediaFileUpload(str(captions_path), mimetype="application/octet-stream")
            ).execute()
            captions_status = "uploaded"
        except Exception as exc:
            captions_status = "failed"
            warnings.append(f"Caption upload failed: {exc}")
            logger.exception("Video uploaded but caption upload failed")
    result = {
        "status": "uploaded", "video_id": video_id,
        "youtube_url": f"https://www.youtube.com/watch?v={video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "privacy_status": privacy,
        "thumbnail_status": thumbnail_status, "captions_status": captions_status,
        "warnings": warnings
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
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
