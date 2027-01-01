"""Check a shop's own copy before it reaches Box or the lab. No customer data is accepted."""

import datetime as dt
import io
import json
import re
import secrets
import zipfile
from decimal import Decimal

from agent.gateway import Box, sha
from agent.snapshots import download, unpack
from lab.trees import tree_digest

SLUG = r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}"
# Shown to the owner and never fetched, so a local or staging address is fine.
ORIGIN = r"https?://[a-z0-9.-]{1,253}(:\d{1,5})?(/[a-zA-Z0-9._~-]+)*/"
FIELDS = {
    "format",
    "origin",
    "timestamp",
    "name",
    "products",
    "offers",
    "plugins",
    "theme",
    "active",
    "wordpress",
    "php",
    "currency",
    "software",
}
# Sent since plugin version 2.1. Older connected shops leave them out.
OPTIONAL = {"template", "checkout"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def themes(s):
    """The active theme, and the parent that a child theme is built on."""
    (theme,) = s["theme"]
    return {theme, s.get("template", theme)}


def expected(s):
    return {"plugins/" + k for k in s["plugins"]} | {"themes/" + k for k in themes(s)}


def validate(s, now=None):
    check(
        isinstance(s, dict)
        and FIELDS <= set(s) <= FIELDS | OPTIONAL
        and s["format"] == 3
        and s.get("checkout", "block") in ("block", "classic"),
        "Update the Whodunit plugin and send the copy again.",
    )
    check(
        isinstance(s["origin"], str) and re.fullmatch(ORIGIN, s["origin"]),
        "The shop address is not supported.",
    )
    stamp = dt.datetime.fromisoformat(s["timestamp"])
    age = ((now or dt.datetime.now(dt.UTC)) - stamp).total_seconds()
    check(
        -60 <= age <= 3600,
        "The copy is out of date. Check the clock on your server and send it again.",
    )
    check(
        isinstance(s["name"], str)
        and 0 < len(s["name"]) <= 180
        and not re.search(r"[@<>\x00-\x1f]", s["name"]),
        "Invalid store name",
    )
    check(re.fullmatch("[A-Z]{3}", s["currency"]), "Invalid currency")
    check(
        isinstance(s["theme"], dict)
        and len(s["theme"]) == 1
        and isinstance(s["plugins"], dict)
        and 1 <= len(s["plugins"]) <= 64,
        "Check software inventory",
    )
    check(
        isinstance(s.get("template", ""), str)
        and re.fullmatch(SLUG, s.get("template", "parent")),
        "Bad parent theme name",
    )
    proof = s["software"]
    check(
        isinstance(proof, dict)
        and set(proof) == expected(s)
        and all(
            isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
            for v in proof.values()
        ),
        "Missing installed software fingerprints",
    )
    for item in [
        s["wordpress"],
        s["php"],
        *s["plugins"],
        *s["plugins"].values(),
        *s["theme"],
        *s["theme"].values(),
    ]:
        check(
            isinstance(item, str) and re.fullmatch(SLUG, item),
            "Bad software name or version",
        )
    check(
        isinstance(s["active"], list)
        and all(
            re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\.php", f
            )
            for f in s["active"]
        )
        and sorted(f.split("/")[0] for f in s["active"]) == sorted(s["plugins"]),
        "Ambiguous activation list",
    )
    check(
        isinstance(s["products"], list)
        and len(s["products"]) <= 20
        and isinstance(s["offers"], list)
        and len(s["offers"]) <= 10,
        "Scenario exceeds limits",
    )
    for item in s["products"]:
        check(
            set(item) == {"name", "price", "virtual"}
            and type(item["virtual"]) is bool
            and isinstance(item["name"], str)
            and 0 < len(item["name"]) <= 256
            and not re.search(r"[@<>\x00-\x1f]", item["name"])
            and re.fullmatch(r"\d{1,10}(\.\d{1,8})?", item["price"]),
            "Invalid product",
        )
    for item in s["offers"]:
        check(
            set(item) == {"kind", "amount"}
            and item["kind"] in ("percent", "fixed_cart", "fixed_product")
            and re.fullmatch(r"\d{1,10}(\.\d{1,8})?", item["amount"])
            and Decimal(item["amount"]) > 0,
            "Invalid offer",
        )
    return s["origin"]


def validate_content(s, content):
    members = unpack(content)
    for name, digest in s["software"].items():
        prefix = "wp-content/" + name + "/"
        measured = tree_digest(
            sorted(
                (k[len(prefix) :], v)
                for k, v in members.items()
                if k.startswith(prefix)
            )
        )
        check(
            measured == digest,
            "The files changed while they were copied. Send it again: " + name,
        )
    roots = {k.split("/")[1] + "/" + k.split("/")[2] for k in members}
    check(roots == expected(s), "Unexpected source package")
    check(
        all("wp-content/plugins/" + entry in members for entry in s["active"]),
        "Missing plugin entry",
    )
    check(
        all(f"wp-content/themes/{t}/style.css" in members for t in themes(s)),
        "Missing theme",
    )


class Workspace(Box):
    """A connected shop's own folder. Shops never share backups, checks or memory."""

    def __init__(self, key):
        super().__init__()
        self.key = key

    def folder(self, *names):
        return super().folder("Stores", self.key, *names)

    def clear(self):
        self.remove(self.folder())


def upload(box, s, content):
    files = {
        "scenario.json": json.dumps(s, sort_keys=True).encode(),
        "content.zip": content,
    }
    now = dt.datetime.now(dt.UTC)
    folder = box.folder(
        "Backups", now.strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(2)
    )
    check(not any(box.items(folder)), "Duplicate upload")
    manifest = {k: s[k] for k in ("wordpress", "php", "theme", "plugins", "origin")}
    manifest.update(
        timestamp=now.isoformat(),
        scenario=True,
        active=[f.split("/")[0] for f in s["active"]],
        files={},
    )
    for key, data in files.items():
        box.put(folder, key, data)
        manifest["files"][key] = {"bytes": len(data), "sha256": sha(data)}
    raw = json.dumps(manifest, sort_keys=True).encode()
    box.put(folder, "manifest.json", raw)
    return {"folder": folder, "manifest_sha256": sha(raw)}


def earlier_plugin(box, case, slug):
    """One plugin's files from the copy that passed, checked against its manifest."""
    row = {"id": case["backups"][0], "name": case["good"]}
    items = {i["name"]: i for i in box.items(row["id"]) if i["type"] == "file"}
    raw = box.get(items["manifest.json"]["id"], 128_000)
    members = download(box, row, items, raw).members
    prefix = f"wp-content/plugins/{slug}/"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            if name.startswith(prefix):
                z.writestr(name.removeprefix("wp-content/plugins/"), data)
    return output.getvalue()
