"""Interactive OAuth authorization for the YouTube Data API."""
from __future__ import annotations
import argparse
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from .common import ROOT

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.force-ssl"]

def authorize(force: bool = False) -> Path:
    client = ROOT / "client_secrets.json"
    token = ROOT / "token.json"
    if not client.is_file():
        raise FileNotFoundError(f"Missing OAuth client file: {client}. Download a Desktop app client JSON from Google Cloud Console.")
    creds = None
    if token.is_file() and not force:
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token.write_text(creds.to_json(), encoding="utf-8")
    return token

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Run browser consent again.")
    args = parser.parse_args()
    print(f"OAuth token saved locally: {authorize(args.force)}")

if __name__ == "__main__":
    main()
