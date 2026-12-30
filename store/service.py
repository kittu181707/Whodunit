"""One private TCP service. No parameters, credentials, plugin updates or shell."""

import json
from socketserver import StreamRequestHandler, TCPServer

from store.backup import backup


class BackupRequest(StreamRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        if self.rfile.readline(32) != b"BACKUP\n":
            self.wfile.write(b"INVALID\n")
            return
        try:
            result = backup("current", {})
        except Exception as exc:  # noqa: BLE001 - never forward store errors to callers
            print("Snapshot failed", type(exc).__name__, flush=True)
            self.wfile.write(b"FAILED\n")
            return
        self.wfile.write(json.dumps(result).encode() + b"\n")


if __name__ == "__main__":
    TCPServer.allow_reuse_address = True
    with TCPServer(("0.0.0.0", 8091), BackupRequest) as service:
        service.serve_forever()
