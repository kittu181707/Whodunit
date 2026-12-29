"""Stream this script to whodunit-agent. It reads no credentials."""

import argparse
import hashlib
import http.client
import json
import os
import re
import secrets
import sys
from urllib.parse import urlsplit

V2 = "http://sprite.internal/v1/gateway"
V1 = "https://api.sprites.dev/v1/gateway"
SIZE = 30_000_000


class ProbeError(Exception):
    pass


def request_list(base, suffix="/list"):
    # Do not follow redirects, pick up workstation proxies or echo response bodies.
    url = urlsplit(base + suffix)
    transport = (
        http.client.HTTPSConnection
        if url.scheme == "https"
        else http.client.HTTPConnection
    )
    client = transport(url.hostname, timeout=12)
    try:
        client.request("GET", url.path + ("?" + url.query if url.query else ""))
        response = client.getresponse()
        print(f"GET {base}{suffix} -> HTTP {response.status}")
        if response.status == 200:
            data = json.loads(response.read(4 * 1024 * 1024))
            if isinstance(data, dict) and (
                suffix != "/list" or isinstance(data.get("connections"), list)
            ):
                return data
            print("Unexpected connector list format.")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        print(f"GET {base}{suffix} failed ({type(exc).__name__}).")
    finally:
        client.close()
    return None


def entries(data, bucket):
    rows = data.get(bucket) or []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ProbeError("Invalid connector list.")
    return rows


def providers(data, bucket):
    names = (row.get("provider") for row in entries(data, bucket))
    return sorted(
        {
            name
            for name in names
            if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", name)
        }
    )


def discover():
    current = request_list(V2)
    legacy = request_list(V1)
    if current is None:
        if legacy is not None:
            raise ProbeError(
                "Only the Sprites 1 gateway responded. Check the Sprite version."
            )
        raise ProbeError("No usable Sprites gateway response.")
    print(
        "Connected providers:", ", ".join(providers(current, "connections")) or "none"
    )
    print(
        "Restricted providers:", ", ".join(providers(current, "restricted")) or "none"
    )
    available = providers(current, "available")
    print(
        "Relevant catalog entries:",
        ", ".join(
            name
            for name in available
            if name.startswith(("box", "fly", "sprite", "openrouter"))
        )
        or "none",
    )
    boxes = [
        row for row in entries(current, "connections") if row.get("provider") == "box"
    ]
    if not boxes:
        if "box" in providers(current, "restricted"):
            raise ProbeError(
                "Box access denied. Review the connector policy for whodunit-agent."
            )
        raise ProbeError("Box is not connected to whodunit-agent.")
    if len(boxes) != 1:
        raise ProbeError(
            "Multiple Box connections. Confirm the demo account before testing."
        )
    base = boxes[0].get("gateway_base_url")
    if not isinstance(base, str) or not re.fullmatch(
        re.escape(V2) + r"/box/[A-Za-z0-9_-]+/?", base
    ):
        raise ProbeError("Missing or unexpected Box gateway_base_url.")
    print("Box gateway discovered. No credentials or connection IDs printed.")
    return base.rstrip("/"), boxes[0].get("usage_snippet", "")


def upload_path(snippet):
    # Fly's Box provider sometimes returns no examples. Its usage notes
    # describe the prefix for direct uploads separately from the API.
    route = "/upload/files/content"
    if route.lstrip("/") in str(snippet):
        return route
    details = request_list(V2, "/list?provider=box") or {}
    provider = details.get("provider")
    if isinstance(provider, dict) and provider.get("provider") == "box":
        if route.lstrip("/") in json.dumps(provider.get("examples")):
            return route
        presentation = provider.get("presentation")
        if isinstance(presentation, dict):
            for note in entries(presentation, "usage_notes"):
                body = str(note.get("body", ""))
                if "/2.0" in body and "/upload for direct uploads" in body:
                    return route
    raise ProbeError("No verified Box upload route. Review Fly's API Usage.")


def upload(base, path, folder, content):
    name = f"whodunit-probe-{secrets.token_hex(8)}.bin"
    boundary = secrets.token_hex(24)
    attrs = json.dumps({"name": name, "parent": {"id": folder}})
    header = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n'
        f"{attrs}\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    end = f"\r\n--{boundary}--\r\n".encode()
    url = urlsplit(base + path)
    client = http.client.HTTPConnection(url.hostname, timeout=90)
    try:
        client.request(
            "POST",
            url.path,
            body=(header, content, end),
            headers={
                "Content-Type": "multipart/form-data; boundary=" + boundary,
                "Content-Length": str(len(header) + len(content) + len(end)),
            },
        )
        response = client.getresponse()
        print(f"POST [Box gateway]{path} -> HTTP {response.status}")
        if response.status != 201:
            raise ProbeError("Box upload failed. Do not proceed to the lab.")
        result = json.loads(response.read(1024 * 1024))
        rows = entries(result, "entries") if isinstance(result, dict) else []
        if len(rows) != 1 or not re.fullmatch("[0-9]+", str(rows[0].get("id"))):
            raise ProbeError("Box did not return a single file ID.")
        print(f"Created {name} ({len(content)} bytes).")
        return str(rows[0]["id"])
    finally:
        client.close()


def download(base, file_id, size):
    url = urlsplit(f"{base}/2.0/files/{file_id}/content")
    for redirects in range(4):
        if redirects:
            # The redirect carries a signed URL. Never log or forward it elsewhere.
            if url.scheme != "https" or url.netloc != "dl.boxcloud.com":
                raise ProbeError("Refusing an unexpected download redirect.")
            client = http.client.HTTPSConnection(url.hostname, timeout=90)
        else:
            client = http.client.HTTPConnection(url.hostname, timeout=90)
        try:
            client.request("GET", url.path + ("?" + url.query if url.query else ""))
            response = client.getresponse()
            print(f"GET {url.hostname} -> HTTP {response.status}")
            if response.status in (301, 302, 303, 307, 308):
                url = urlsplit(response.getheader("Location", ""))
                continue
            if response.status != 200:
                raise ProbeError("Box download failed. Do not proceed to the lab.")
            digest = hashlib.sha256()
            received = 0
            while chunk := response.read(65536):
                received += len(chunk)
                if received > size:
                    raise ProbeError("Oversize download.")
                digest.update(chunk)
            print(
                f"Received {received} bytes, client followed {redirects} redirect(s)."
            )
            if received != size:
                raise ProbeError("Truncated download.")
            return digest.hexdigest()
        finally:
            client.close()
    raise ProbeError("Too many download redirects.")


def round_trip(base, snippet, folder):
    path = upload_path(snippet)
    content = os.urandom(SIZE)
    expected = hashlib.sha256(content).hexdigest()
    print(f"Source SHA-256   {expected}")
    file_id = upload(base, path, folder, content)
    actual = download(base, file_id, SIZE)
    print(f"Download SHA-256 {actual}")
    if actual != expected:
        raise ProbeError("Box checksum mismatch. Do not proceed to the lab.")
    print("Box round trip passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--box-folder")
    args = parser.parse_args()
    try:
        gateway, usage = discover()
        if args.box_folder is not None:
            if not re.fullmatch("[0-9]+", args.box_folder):
                raise ProbeError("Expected a numeric Box folder ID.")
            round_trip(gateway, usage, args.box_folder)
    except ProbeError as exc:
        print(f"Stopped. {exc}")
        sys.exit(1)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        print(f"Stopped. Box transport or response error ({type(exc).__name__}).")
        sys.exit(1)
