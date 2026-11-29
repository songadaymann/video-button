"""One isolated, bounded download. Receives a public URL on stdin; never shell-evaluates it."""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlsplit

MAX_BYTES = int(os.environ.get("MAX_VIDEO_BYTES", "200000000"))
MAX_SECONDS = int(os.environ.get("MAX_VIDEO_SECONDS", "1200"))


def public_url(value: object, resolve: bool = True) -> str:
    if not isinstance(value, str) or len(value) > 8192 or any(ord(c) < 32 for c in value):
        raise ValueError("Share a public video link.")
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower().rstrip(".")
        if url.scheme not in ("https", "http") or not host or url.username or url.password:
            raise ValueError()
        if url.port not in (None, 80, 443) or host == "localhost" or host.endswith((".local", ".localhost")):
            raise ValueError()
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            addresses = [ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, url.port or 443)] if resolve else []
        if any(not address.is_global for address in addresses):
            raise ValueError()
    except (ValueError, OSError):
        raise ValueError("Only public HTTP or HTTPS video links are supported.") from None
    return value


def restrict_dns():
    original = socket.getaddrinfo

    def resolve(host, port, *args, **kwargs):
        addresses = original(host, port, *args, **kwargs)
        if any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise OSError("The video site resolved to a private network address.")
        return addresses

    socket.getaddrinfo = resolve


def write_json(path: Path, value: dict):
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.writing")
    try:
        temporary.write_text(json.dumps(value))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def friendly_error(error: object) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    lower = text.lower()
    if any(word in lower for word in ("sign in", "login", "log in", "cookies", "authentication")):
        return "This video needs a sign-in or the site blocked the downloader. Try a public post link."
    if any(word in lower for word in ("drm", "protected")):
        return "This video is protected and can't be saved by this tool."
    if "403" in lower or "429" in lower or "bot" in lower:
        return "The site blocked this download. Try again later or share a different public video."
    text = re.sub(r"https?://\S+", "[video link]", text)
    text = re.sub(r"/(?:tmp|private|Users|home)/[^\s]+", "[temporary file]", text)
    return text.replace("ERROR: ", "").strip()[:300] or "The site didn't provide a downloadable video."


def probe(path: Path) -> dict:
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                            capture_output=True, text=True, check=True, timeout=25)
    return json.loads(result.stdout)


def download(url: str, folder: Path):
    from yt_dlp import YoutubeDL

    public_url(url)
    restrict_dns()
    progress_path = folder / "progress.json"
    saved: list[Path] = []
    progress_lock = threading.Lock()
    last_progress = 0.0

    def progress(data):
        nonlocal last_progress
        if data.get("downloaded_bytes", 0) > MAX_BYTES:
            raise ValueError("This video is too large. The current limit is 200 MB per video.")
        with progress_lock:
            now = time.monotonic()
            if now - last_progress < 0.25 and data.get("status") != "finished": return
            last_progress = now
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            percent = min(95, int(data.get("downloaded_bytes", 0) / total * 90)) if total else None
            write_json(progress_path, {"phase": "downloading", "percent": percent})

    def filter_video(info, *, incomplete=False):
        if info.get("is_live"):
            return "Live streams aren't supported. Try the finished recording."
        if info.get("duration", 0) and info["duration"] > MAX_SECONDS:
            return "This video is longer than the current 20-minute limit."
        if info.get("filesize", 0) and info["filesize"] > MAX_BYTES:
            return "This video is larger than the current 200 MB limit."
        return None

    class QuietLogger:
        def debug(self, message): pass
        def warning(self, message): pass
        def error(self, message): pass

    options = {
        "format": "bestvideo*+bestaudio/best", "format_sort": ["res", "fps"],
        "merge_output_format": "mkv", "noplaylist": True, "playlist_items": "1",
        "paths": {"home": str(folder)}, "outtmpl": {"default": "source.%(ext)s"},
        "quiet": True, "no_warnings": True, "noprogress": True, "logger": QuietLogger(),
        "progress_hooks": [progress], "post_hooks": [lambda name: saved.append(Path(name).resolve())],
        "socket_timeout": 15, "retries": 2, "fragment_retries": 2,
        "concurrent_fragment_downloads": 2, "cachedir": False, "enable_file_urls": False,
        "max_filesize": MAX_BYTES, "match_filter": filter_video, "hls_prefer_native": True,
        "js_runtimes": {"node": {}}, "remote_components": set(),
    }
    write_json(progress_path, {"phase": "extracting", "percent": None})
    with YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
    if info and info.get("entries") is not None:
        info = next((item for item in info["entries"] if item), None)
    if not info or not saved:
        raise ValueError("No video was returned. Open the individual video or post and share that link.")
    source = saved[-1]
    source.relative_to(folder)
    metadata = probe(source)
    video = next((s for s in metadata["streams"] if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in metadata["streams"] if s.get("codec_type") == "audio"), None)
    if not video:
        raise ValueError("This link didn't provide a video track.")
    if float(metadata.get("format", {}).get("duration", 0)) > MAX_SECONDS:
        raise ValueError("This video is longer than the current 20-minute limit.")
    write_json(progress_path, {"phase": "preparing", "percent": 95})
    output = folder / "video.mp4"
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(source),
            "-map", f"0:{video['index']}"]
    if video.get("codec_name") in ("h264", "hevc"):
        args += ["-c:v", "copy"]
        if video["codec_name"] == "hevc": args += ["-tag:v", "hvc1"]
    else:
        args += ["-c:v", "libx264", "-crf", "20", "-preset", "fast", "-threads", "1", "-pix_fmt", "yuv420p",
                 "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]
    if audio:
        args += ["-map", f"0:{audio['index']}"]
        if audio.get("codec_name") == "aac" and audio.get("channels", 2) <= 2:
            args += ["-c:a", "copy"]
        else:
            args += ["-c:a", "aac", "-b:a", "192k", "-ac", "1" if audio.get("channels") == 1 else "2"]
    args += ["-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(output)]
    converted = subprocess.run(args, capture_output=True, timeout=300)
    if converted.returncode:
        raise ValueError("The video downloaded, but couldn't be prepared for Photos.")
    if output.stat().st_size > MAX_BYTES:
        raise ValueError("The prepared video exceeds the current 200 MB limit.")
    result = probe(output)
    if not any(s.get("codec_type") == "video" and s.get("codec_name") in ("h264", "hevc") for s in result["streams"]):
        raise ValueError("Couldn't verify a Photos-compatible video.")
    if audio and not any(s.get("codec_type") == "audio" for s in result["streams"]):
        raise ValueError("The prepared video is missing its sound.")
    for path in folder.glob("source.*"):
        if path.is_file(): path.unlink()
    write_json(folder / "result.json", {"title": str(info.get("title") or "Video")[:150],
                                        "bytes": output.stat().st_size})


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve()
    try:
        download(json.load(sys.stdin)["url"], target)
    except Exception as error:
        write_json(target / "error.json", {"message": friendly_error(error)})
        sys.exit(1)
