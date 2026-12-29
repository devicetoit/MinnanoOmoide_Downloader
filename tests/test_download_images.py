"""02_download_images.py のテスト。ローカルのHTTPサーバーに対してダウンロードする。"""

import http.server
import importlib.util
import os
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("download_images", ROOT / "02_download_images.py")
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


class Handler(http.server.BaseHTTPRequestHandler):
    hits = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        Handler.hits[self.path] = Handler.hits.get(self.path, 0) + 1
        if self.path == "/png":
            self._send(200, PNG, "image/png")
        elif self.path == "/jpeg-no-type":
            self._send(200, JPEG, None)
        elif self.path == "/flaky":
            if Handler.hits[self.path] < 3:
                self._send(503, b"busy", "text/plain")
            else:
                self._send(200, JPEG, "image/jpeg")
        elif self.path == "/gone":
            self._send(404, b"nope", "text/plain")
        else:
            self._send(500, b"error", "text/plain")

    def _send(self, status, body, content_type):
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class DownloadImagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dl.RETRY_BACKOFF = 0
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        Handler.hits = {}
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_detect_extension(self):
        self.assertEqual(dl.detect_extension("image/png; charset=binary", b""), ".png")
        self.assertEqual(dl.detect_extension("application/octet-stream", JPEG), ".jpg")
        self.assertEqual(dl.detect_extension(None, b"GIF89a...."), ".gif")
        self.assertEqual(dl.detect_extension(None, b"RIFF\x00\x00\x00\x00WEBP"), ".webp")
        self.assertEqual(dl.detect_extension(None, b"\x00\x00\x00\x18ftypheic"), ".heic")
        self.assertEqual(dl.detect_extension(None, b"unknown"), ".jpg")

    def test_saves_with_detected_extension(self):
        self.assertEqual(dl.download_image(self.base + "/png", 0, self.out), ("saved", None))
        self.assertEqual(dl.download_image(self.base + "/jpeg-no-type", 1, self.out), ("saved", None))
        self.assertEqual(sorted(os.listdir(self.out)), ["image_0000.png", "image_0001.jpg"])

    def test_skips_existing_and_overwrite(self):
        dl.download_image(self.base + "/png", 0, self.out)
        self.assertEqual(dl.download_image(self.base + "/png", 0, self.out), ("skipped", None))
        self.assertEqual(Handler.hits["/png"], 1)
        # 上書き時は、拡張子の違う古いファイルを残さない
        Path(self.out, "image_0001.png").write_bytes(PNG)
        self.assertEqual(dl.download_image(self.base + "/jpeg-no-type", 1, self.out, overwrite=True)[0], "saved")
        self.assertEqual(sorted(os.listdir(self.out)), ["image_0000.png", "image_0001.jpg"])

    def test_partial_file_is_not_treated_as_done(self):
        Path(self.out, "image_0000.part").write_bytes(b"half")
        self.assertEqual(dl.download_image(self.base + "/png", 0, self.out), ("saved", None))
        self.assertEqual(sorted(os.listdir(self.out)), ["image_0000.png"])

    def test_retries_temporary_errors(self):
        self.assertEqual(dl.download_image(self.base + "/flaky", 0, self.out), ("saved", None))
        self.assertEqual(Handler.hits["/flaky"], 3)

    def test_error_leaves_no_file(self):
        status, message = dl.download_image(self.base + "/gone", 0, self.out)
        self.assertEqual(status, "error")
        self.assertIn("/gone", message)
        self.assertEqual(os.listdir(self.out), [])

    def test_download_all_counts(self):
        urls = [self.base + "/png", self.base + "/gone", self.base + "/jpeg-no-type"]
        self.assertEqual(dl.download_all_images(urls, self.out), {"saved": 2, "skipped": 0, "error": 1})
        self.assertEqual(dl.download_all_images(urls, self.out), {"saved": 0, "skipped": 2, "error": 1})


if __name__ == "__main__":
    unittest.main()
