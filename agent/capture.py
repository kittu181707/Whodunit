"""Request a snapshot from the store's single-purpose private Fly service."""

import json
import re
import socket
import time

ENDPOINT = ("backup--whodunit-store.sprite.internal", 8091)


def capture():
    # Retry a cold connection only. Never resend a submitted backup request.
    for attempt in range(3):
        try:
            connection = socket.create_connection(ENDPOINT, timeout=65)
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2)
    with connection:
        connection.settimeout(300)
        connection.sendall(b"BACKUP\n")
        with connection.makefile("rb") as stream:
            data = stream.readline(512)
    if not data.startswith(b"{") or not data.endswith(b"\n"):
        raise RuntimeError("Store could not complete the backup")
    receipt = json.loads(data)
    if (
        not isinstance(receipt, dict)
        or not re.fullmatch(r"[0-9]{1,24}", receipt.get("folder", ""))
        or not re.fullmatch(r"[0-9a-f]{64}", receipt.get("manifest_sha256", ""))
    ):
        raise ValueError("Invalid store backup receipt")
    return receipt
