import importlib.util
import pathlib
import unittest
import tempfile
import json
from concurrent.futures import ThreadPoolExecutor

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "container/engine.py"
spec = importlib.util.spec_from_file_location("iphone_engine", SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class EngineChecks(unittest.TestCase):
    def test_rejects_nonpublic_targets(self):
        for url in ["file:///etc/passwd", "http://127.0.0.1", "http://10.0.0.1", "http://[::1]/", "http://169.254.169.254", "http://localhost", "http://test.local", "https://user:password@www.example.com", "https://www.example.com:8080"]:
            with self.subTest(url=url), self.assertRaises(ValueError): engine.public_url(url, resolve=False)

    def test_errors_do_not_disclose_signed_links(self):
        error = engine.friendly_error("Failed: https://cdn.example/video?token=private /tmp/video-button/secret/file.mp4")
        self.assertNotIn("token=", error)
        self.assertNotIn("/tmp/", error)

    def test_login_and_blocking_are_explained(self):
        self.assertIn("sign-in", engine.friendly_error("Sign in to view this video"))
        self.assertIn("blocked", engine.friendly_error("HTTP Error 403: Forbidden"))

    def test_parallel_fragment_progress_is_atomic(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "progress.json"
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda index: engine.write_json(path, {"percent": index}), range(100)))
            self.assertIn("percent", json.loads(path.read_text()))
            self.assertEqual(len(list(path.parent.iterdir())), 1)


if __name__ == "__main__": unittest.main()
