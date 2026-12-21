import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from scripts.staging_smoke import HEADERS, run


class SyntheticHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(503 if self.path == "/api/ready" else 200)
        self.send_header("Content-Type", "text/html" if self.path == "/" else "application/json")
        for k, v in HEADERS.items():
            if self.path != "/api/ready" or k != "Cache-Control":
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(
            b"<html></html>" if self.path == "/" else b'{"status":"ok","sha":"synthetic"}'
        )


class Smoke(unittest.TestCase):
    def test_loopback(self):
        with HTTPServer(("127.0.0.1", 0), SyntheticHandler) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                result = run(url, url)
            finally:
                server.shutdown()
                thread.join()
        health, ready, page = result["checks"]
        self.assertTrue(health["ok"] and page["ok"])
        self.assertEqual(health["sha"], "synthetic")
        self.assertEqual(ready["status"], 503)
        self.assertEqual(ready["invalidHeaders"], ["Cache-Control"])
        self.assertFalse(result["ok"])

    def test_reject_http(self):
        with self.assertRaises(ValueError):
            run("http://example.invalid", "http://example.invalid")
