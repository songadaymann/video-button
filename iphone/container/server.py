"""Private container HTTP service. Only the authenticated Worker can route to it."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import urlsplit

from engine import public_url


@dataclass
class Job:
    id: str
    folder: Path
    status: str = "queued"
    message: str = "Waiting to download…"
    created: float = field(default_factory=time.time)
    process: subprocess.Popen | None = None
    result: dict = field(default_factory=dict)


class Jobs:
    def __init__(self, root: Path | None = None):
        self.root = root or Path(tempfile.gettempdir()) / "video-button"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1)

    def cleanup(self):
        for ident, job in list(self.jobs.items()):
            if job.status in ("ready", "error", "cancelled") and time.time() - job.created > 600:
                shutil.rmtree(job.folder, ignore_errors=True)
                self.jobs.pop(ident, None)

    def create(self, url: str) -> Job:
        public_url(url, resolve=False)
        with self.lock:
            self.cleanup()
            if sum(job.status in ("queued", "working") for job in self.jobs.values()) >= 3:
                raise ValueError("The downloader is busy. Try again in a minute.")
            if len(self.jobs) >= 8:
                raise ValueError("Please wait a few minutes before downloading more videos.")
            ident = str(uuid.uuid4())
            folder = self.root / ident
            folder.mkdir(mode=0o700)
            job = self.jobs[ident] = Job(ident, folder)
            self.pool.submit(self.work, job, url)
            return job

    def work(self, job: Job, url: str):
        with self.lock:
            if job.status == "cancelled": return
            job.status = "working"
            process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("engine.py")), str(job.folder)],
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
            job.process = process
        try:
            process.communicate(json.dumps({"url": url}).encode(), timeout=420)
            with self.lock:
                if job.status == "cancelled": return
                if process.returncode == 0 and (job.folder / "video.mp4").exists():
                    job.result = json.loads((job.folder / "result.json").read_text())
                    job.status, job.message = "ready", "Ready to save into Photos."
                else:
                    error = job.folder / "error.json"
                    job.status = "error"
                    job.message = json.loads(error.read_text()).get("message", "The download failed.") if error.exists() else "The download failed. Try another public video link."
        except subprocess.TimeoutExpired:
            self.stop_process(job)
            job.status, job.message = "error", "This download took too long. Try a shorter video or try again later."
        except Exception:
            self.stop_process(job)
            job.status, job.message = "error", "The download couldn't finish. Please try again."
        finally:
            with self.lock:
                job.process = None
                if job.status != "ready": shutil.rmtree(job.folder, ignore_errors=True)

    @staticmethod
    def stop_process(job: Job):
        process = job.process
        if process and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            except ProcessLookupError:
                pass

    def cancel(self, job: Job):
        with self.lock:
            job.status, job.message = "cancelled", "Download removed."
            self.stop_process(job)
            shutil.rmtree(job.folder, ignore_errors=True)
            self.jobs.pop(job.id, None)

    def describe(self, job: Job) -> dict:
        with self.lock:
            response = {"id": job.id, "status": job.status, "message": job.message, **job.result}
            progress = job.folder / "progress.json"
            if job.status == "working" and progress.exists():
                try: response.update(json.loads(progress.read_text()))
                except (OSError, ValueError): pass
            return response


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    jobs: Jobs

    def log_message(self, *args):
        pass  # Do not persist post links or private job URLs in access logs.

    def respond(self, status: int, body: dict):
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        if self.path != "/v1/jobs": return self.respond(404, {"status": "error", "message": "Unknown action."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384: raise ValueError("Share one video link at a time.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict): raise ValueError("Share one video link.")
            job = self.jobs.create(payload.get("url"))
            self.respond(202, self.jobs.describe(job))
        except (ValueError, TypeError):
            self.respond(400, {"status": "error", "message": "Share a public video link, or try again if the downloader is busy."})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health": return self.respond(200, {"ok": True})
        match = re.fullmatch(r"/v1/jobs/([a-f0-9-]{36})(/file)?", path)
        if not match: return self.respond(404, {"status": "error", "message": "Unknown download."})
        with self.jobs.lock:
            job = self.jobs.jobs.get(match[1])
        if not job: return self.respond(410, {"status": "error", "message": "This download expired. Share the link again to restart it."})
        if not match[2]: return self.respond(200, self.jobs.describe(job))
        if job.status != "ready": return self.respond(409, {"status": "error", "message": "This video isn't ready yet."})
        try:
            with (job.folder / "video.mp4").open("rb") as video:
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Disposition", 'attachment; filename="video.mp4"')
                self.send_header("Content-Length", str(os.fstat(video.fileno()).st_size))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                shutil.copyfileobj(video, self.wfile, 128 * 1024)
        except (BrokenPipeError, ConnectionResetError): pass
        except OSError: self.close_connection = True

    def do_DELETE(self):
        match = re.fullmatch(r"/v1/jobs/([a-f0-9-]{36})", urlsplit(self.path).path)
        if match:
            with self.jobs.lock: job = self.jobs.jobs.get(match[1])
            if job: self.jobs.cancel(job)
        self.respond(200, {"ok": True})


def serve():
    Handler.jobs = Jobs()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()


if __name__ == "__main__": serve()
