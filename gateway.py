"""Box and LLM access only through Fly's credential-injecting gateway."""

import hashlib
import http.client
import json
import re
import secrets
import time
from urllib.parse import urlsplit

GATEWAY = "http://sprite.internal/v1/gateway"
LIMIT = 49_000_000


class GatewayError(RuntimeError):
    def __init__(self, status, *, renewing=False):
        self.renewing = renewing
        self.status = status
        super().__init__(f"Gateway HTTP {status}")


def call(url, body=None, kind="application/json", limit=2_000_000):
    # The connector can return a transient 500 when a Sprite wakes up.
    # A POST may have committed even if the response failed. Never repeat it.
    # The Box OAuth bridge can take over a minute to renew a dormant connection.
    delays = (1, 2, 4, 8, 15, 20, 25, 30)
    started = time.monotonic()
    for attempt in range(len(delays) + 1):
        try:
            return request(url, body, kind, limit, 0)
        except GatewayError as error:
            if (
                body is not None
                or error.status not in {500, 502, 503, 504}
                or attempt == len(delays)
                or (attempt >= 2 and not error.renewing)
                or time.monotonic() - started >= 120
            ):
                raise
            time.sleep(delays[attempt])


def request(url, body, kind, limit, redirects, method=None):
    u = urlsplit(url)
    if not redirects and u.netloc == "sprite.internal" and u.scheme == "http":
        c = http.client.HTTPConnection(u.hostname, timeout=90)
    elif (
        0 < redirects < 4
        and u.netloc == "dl.boxcloud.com"
        and u.scheme == "https"
        and body is None
    ):
        c = http.client.HTTPSConnection(u.hostname, timeout=90)
    else:
        raise ValueError("Unexpected gateway or redirect")
    try:
        c.request(
            method or ("GET" if body is None else "POST"),
            u.path + ("?" + u.query if u.query else ""),
            body,
            {"Content-Type": kind} if body else {},
        )
        r = c.getresponse()
        if r.status in (301, 302, 303, 307, 308) and body is None and method is None:
            return request(
                r.getheader("Location", ""), None, kind, limit, redirects + 1
            )
        if r.status not in (200, 201, 204):
            renewing = (
                r.status == 500
                and body is None
                and url.startswith(GATEWAY + "/box/")
                and b"oauth_unreachable" in r.read(512)
            )
            raise GatewayError(r.status, renewing=renewing)
        data = r.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Response exceeds limit")
        return data
    finally:
        c.close()


def connections():
    return json.loads(call(GATEWAY + "/list", limit=5_000_000))["connections"]


def base(row):
    s = row["gateway_base_url"].rstrip("/")
    if not re.fullmatch(
        re.escape(GATEWAY + "/" + row["provider"] + "/") + r"[a-zA-Z0-9_-]+", s
    ):
        raise ValueError("Unexpected connector URL")
    return s


def number(value):
    if not re.fullmatch("[0-9]{1,24}", str(value)):
        raise ValueError("Invalid Box ID")
    return str(value)


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Box:
    def __init__(self):
        (row,) = [c for c in connections() if c["provider"] == "box"]
        self.root = base(row)

    def items(self, parent):
        offset = 0
        while True:
            page = json.loads(
                call(
                    f"{self.root}/2.0/folders/{number(parent)}/items?limit=100&offset={offset}&fields=id,name,type,size"
                )
            )
            yield from page["entries"]
            offset += len(page["entries"])
            if not page["entries"] or offset >= page["total_count"]:
                return

    def folder(self, *names):
        parent = "0"
        for name in ("Whodunit", *names):
            found = next(
                (
                    i
                    for i in self.items(parent)
                    if i["type"] == "folder" and i["name"] == name
                ),
                None,
            )
            if not found:
                found = json.loads(
                    call(
                        self.root + "/2.0/folders",
                        json.dumps({"name": name, "parent": {"id": parent}}).encode(),
                    )
                )
            parent = number(found["id"])
        return parent

    def get(self, file_id, limit=LIMIT):
        return call(f"{self.root}/2.0/files/{number(file_id)}/content", limit=limit)

    def put(self, parent, name, data):
        if len(data) > LIMIT or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
            raise ValueError("Unsupported upload")
        boundary = secrets.token_hex(24)
        attrs = json.dumps({"name": name, "parent": {"id": number(parent)}})
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n{attrs}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
            + data
            + f"\r\n--{boundary}--\r\n".encode()
        )
        (entry,) = json.loads(
            call(
                self.root + "/upload/files/content",
                body,
                "multipart/form-data; boundary=" + boundary,
            )
        )["entries"]
        if entry.get("size", len(data)) != len(data):
            raise ValueError("Short upload")
        return number(entry["id"])

    def rename(self, folder, name):
        request(
            f"{self.root}/2.0/folders/{number(folder)}",
            json.dumps({"name": name}).encode(),
            "application/json",
            2_000_000,
            0,
            "PUT",
        )

    def remove(self, folder):
        """Delete one folder and everything in it. Sent once, never repeated."""
        request(
            f"{self.root}/2.0/folders/{number(folder)}?recursive=true",
            None,
            "application/json",
            2_000_000,
            0,
            "DELETE",
        )
