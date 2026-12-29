"""Exercise the full transfer over loopback, without contacting Fly or Box."""

import hashlib
import http.client
import io
import os
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from phase0 import probe


class LoopbackHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        packet = self.rfile.read(size)
        boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
        parts = packet.split(b"--" + boundary)
        if (
            self.path != "/box/test/upload/files/content"
            or self.headers.get("Authorization")
            or self.headers.get("Transfer-Encoding")
            or len(parts) != 4
            or b'name="attributes"' not in parts[1]
            or b'name="file"' not in parts[2]
            or parts[3] != b"--\r\n"
        ):
            self.send_error(400)
            return
        self.server.content = parts[2].split(b"\r\n\r\n", 1)[1].removesuffix(b"\r\n")
        self.send_response(201)
        self.end_headers()
        self.wfile.write(b'{"entries":[{"id":"123"}]}')

    def do_GET(self):
        if self.path != "/box/test/2.0/files/123/content" or self.headers.get(
            "Authorization"
        ):
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.server.content)))
        self.end_headers()
        self.wfile.write(self.server.content)


class LoopbackTest(unittest.TestCase):
    def test_full_30_mb_over_loopback(self):
        # Use real HTTP on an OS-assigned local port. Only the destination changes.
        connection = http.client.HTTPConnection
        with HTTPServer(("127.0.0.1", 0), LoopbackHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:

                def local(host, timeout):
                    self.assertEqual(host, "sprite.internal")
                    return connection(*server.server_address, timeout=timeout)

                print(
                    "Offline 30 MB loopback test. Both HTTP responses come from localhost."
                )
                base = "http://sprite.internal/box/test"
                with (
                    patch.object(probe.http.client, "HTTPConnection", local),
                    redirect_stdout(io.StringIO()),
                ):
                    payload = os.urandom(probe.SIZE)
                    file_id = probe.upload(base, "/upload/files/content", "0", payload)
                    self.assertEqual(len(server.content), 30_000_000)
                    digest = probe.download(base, file_id, len(payload))
                    self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
                print(f"Loopback {len(payload)} bytes. SHA-256 matched: {digest}")
            finally:
                server.shutdown()
                thread.join()
