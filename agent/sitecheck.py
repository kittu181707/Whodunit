"""One user-specified public HTTPS page. No cookies, links, forms or redirect following."""

import http.client
import ipaddress
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit


class Title(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.active = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.title += data[:180]


def target(url):
    u = urlsplit(url)
    host = u.hostname or ""
    if (
        not url.isascii()
        or re.search(r"[\s\\?#]", url)
        or u.scheme != "https"
        or u.netloc.lower() != host
        or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
        or not re.fullmatch(r"(/[a-zA-Z0-9_-]+)*/?", u.path)
        or re.search(
            r"/(?:admin|wp-admin|wp-json|logout|remove|delete|add-to-cart|order-pay|cancel)(?:/|$)",
            u.path,
            re.IGNORECASE,
        )
    ):
        raise ValueError(
            "Use a public HTTPS page without credentials, parameters or action links."
        )
    return host, u.path or "/"


def address(host):
    rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in rows:
        ip = ipaddress.ip_address(addr[0])
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or (
                ip.version == 6
                and (
                    ip.ipv4_mapped
                    or ip.sixtofour
                    or ip.teredo
                    or ip in ipaddress.ip_network("64:ff9b::/96")
                )
            )
        ):
            raise ValueError("Only public websites can be checked.")
    return rows[0][4][0]


def inspect_page(url):
    start = time.monotonic()
    host, path = target(url)
    ip = address(host)
    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, timeout=8, context=ctx)
    try:
        with socket.create_connection((ip, 443), timeout=8) as raw:
            conn.sock = ctx.wrap_socket(raw, server_hostname=host)
            conn.request(
                "GET",
                path,
                headers={"User-Agent": "Whodunit page check", "Accept": "text/html"},
            )
            response = conn.getresponse()
            parser = Title()
            if response.getheader("Content-Type", "").lower().startswith("text/html"):
                parser.feed(response.read(128 * 1024).decode("utf-8", "replace"))
            return {
                "host": host,
                "status": response.status,
                "title": " ".join(parser.title.split())[:180],
                "ms": round(1000 * (time.monotonic() - start)),
                "checkout_tested": False,
            }
    finally:
        conn.close()
