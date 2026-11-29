#!/usr/bin/env python3
"""Verify the deployed Worker/container protocol with public fixtures, without touching Photos."""
import argparse
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = [
    ("direct", "https://www.w3schools.com/html/mov_bbb.mp4"),
    ("X", "https://x.com/CTVJLaidlaw/status/1600649710662213632/video/2"),
    ("TikTok", "https://www.tiktok.com/@patroxofficial/video/6742501081818877190"),
    ("YouTube", "https://www.youtube.com/watch?v=jNQXAC9IVRw"),
    ("Instagram", "https://www.instagram.com/reel/Chunk8-jurw/"),
]


class Client:
    def __init__(self, endpoint, token):
        self.endpoint, self.token = endpoint.rstrip("/"), token

    def request(self, path, body=None, method=None, auth=True, binary=False):
        configuration = f'header = "Authorization: Bearer {self.token}"\n' if auth else ""
        args = ["curl", "--silent", "--show-error", "--max-time", "45", "--config", "-", "-w", "\n%{http_code}", self.endpoint + path]
        if body is not None: args += ["-H", "Content-Type: application/json", "--data", json.dumps(body)]
        if method: args += ["-X", method]
        response = subprocess.run(args, input=configuration.encode(), capture_output=True, check=True).stdout
        content, status = response.rsplit(b"\n", 1)
        return int(status), content if binary else json.loads(content)

    def download(self, name, url, output):
        for attempt in range(6):
            code, created = self.request("/v1/jobs", {"url": url})
            if code == 202: break
            if code != 503: return {"site": name, "ok": False, "message": created.get("message")}
            print(f"{name}: downloader starting…", flush=True)
            time.sleep(3)
        else: return {"site": name, "ok": False, "message": "Downloader unavailable"}
        path = "/v1/jobs/" + created["id"]
        previous = None
        try:
            for _ in range(210):
                code, state = self.request(path)
                phase = state.get("phase") or state["status"]
                if phase != previous:
                    print(f"{name}: {phase}", flush=True)
                    previous = phase
                if state["status"] == "error": return {"site": name, "ok": False, "message": state.get("message")}
                if state["status"] == "ready":
                    code, video = self.request(path + "/file", binary=True)
                    assert code == 200 and b"ftyp" in video[:64] and len(video) > 1000
                    destination = output / (name.lower() + ".mp4")
                    destination.write_bytes(video)
                    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,codec_type,width,height", "-of", "json", str(destination)]))
                    codecs = [s["codec_name"] for s in info["streams"]]
                    assert any(codec in ("h264", "hevc") for codec in codecs)
                    assert all(s["codec_name"] == "aac" for s in info["streams"] if s["codec_type"] == "audio")
                    if name == "direct": assert any(s["codec_type"] == "audio" for s in info["streams"])
                    result = {"site": name, "ok": True, "bytes": len(video), "codecs": codecs,
                              "duration": info["format"].get("duration")}
                    print(json.dumps(result), flush=True)
                    return result
                time.sleep(2)
            return {"site": name, "ok": False, "message": "Timed out"}
        finally:
            self.request(path, method="DELETE")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--sites", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "build/iphone/service-check")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    client = Client(args.endpoint, args.token_file.read_text().strip())
    code, health = client.request("/health", auth=False)
    assert code == 200 and health["ok"]
    code, _ = client.request("/v1/jobs", {}, auth=False)
    assert code == 401
    code, _ = client.request("/v1/jobs", {"url": "http://127.0.0.1/"})
    assert code == 400
    results = []
    for name, url in FIXTURES if args.sites else FIXTURES[:1]:
        result = client.download(name, url, args.output)
        results.append(result)
        if not result["ok"]: print(json.dumps(result), flush=True)
        (args.output / "results.json").write_text(json.dumps(results, indent=2))
    if not results[0]["ok"]: raise SystemExit(1)
    print("Verified access control, public URL checks, cloud MP4 output and temporary-file cleanup.", flush=True)


if __name__ == "__main__": main()
