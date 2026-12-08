"""Environment health check. Emits machine-readable JSON."""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from .common import ROOT, OUTPUT

def check() -> dict:
    load_dotenv(ROOT / ".env")
    checks = {}
    checks["python"] = {"ok": sys.version_info >= (3, 10), "version": sys.version.split()[0], "required": "3.10+"}
    for binary in ("ffmpeg", "ffprobe"):
        from shutil import which
        path = which(binary)
        checks[binary] = {"ok": bool(path), "path": path}
    for module in ("edge_tts", "PIL", "requests", "googleapiclient", "google_auth_oauthlib"):
        checks[f"dependency_{module}"] = {"ok": importlib.util.find_spec(module) is not None}
    try:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        probe = OUTPUT / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks["output_directory"] = {"ok": True, "path": str(OUTPUT)}
    except OSError as exc:
        checks["output_directory"] = {"ok": False, "error": str(exc), "path": str(OUTPUT)}
    checks["pexels"] = {"ok": bool(os.getenv("PEXELS_API_KEY")), "optional": True, "configured": bool(os.getenv("PEXELS_API_KEY"))}
    secrets = ROOT / "client_secrets.json"
    token = ROOT / "token.json"
    checks["youtube_oauth"] = {
        "ok": secrets.is_file() and token.is_file(),
        "client_secrets_present": secrets.is_file(),
        "token_present": token.is_file(),
        "optional_for_local_render": True
    }
    return {"ok": all(v.get("ok", False) for k, v in checks.items()
                      if k not in {"pexels", "youtube_oauth"}), "checks": checks}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-youtube", action="store_true")
    args = parser.parse_args()
    result = check()
    if args.require_youtube:
        result["ok"] = result["ok"] and result["checks"]["youtube_oauth"]["ok"]
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ok"] else 1)

if __name__ == "__main__":
    main()
