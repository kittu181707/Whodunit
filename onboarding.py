"""Consent-based WooCommerce scenario intake. No remote code or credential collection."""

import datetime as dt
import io
import json
import re
import stat
import zipfile
from decimal import Decimal

from gateway import LIMIT, Box, sha
from lab.trees import tree_digest
from sitecheck import target
from snapshots import unpack

SLUG = r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(s, origin, now=None):
    fields = {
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
    }
    if isinstance(s, dict) and s.get("format") == 2:
        fields.add("software")
    check(
        isinstance(s, dict)
        and set(s) == fields
        and type(s["format"]) is int
        and s["format"] in (1, 2),
        "Expected a Whodunit checkout export.",
    )
    check(
        target(origin) == target(s["origin"]) and target(origin)[1] == "/",
        "Export does not match the store homepage.",
    )
    stamp = dt.datetime.fromisoformat(s["timestamp"])
    age = ((now or dt.datetime.now(dt.UTC)) - stamp).total_seconds()
    check(-60 <= age <= 3600, "Download a fresh export (within one hour).")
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
    if s["format"] == 2:
        proof = s["software"]
        check(
            isinstance(proof, dict)
            and set(proof)
            == {"plugins/" + k for k in s["plugins"]}
            | {"themes/" + k for k in s["theme"]}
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
            set(item) == {"name", "price"}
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
    return "https://" + target(origin)[0]


def package(s, packages):
    """Only explicitly reviewed, local packages. No network lookup by a remote slug."""
    output = io.BytesIO()
    total = 0
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as out:
        for section in ("plugins", "themes"):
            for slug, version in s[
                "plugins" if section == "plugins" else "theme"
            ].items():
                check(
                    re.fullmatch(SLUG, slug) and re.fullmatch(SLUG, version),
                    "Invalid package",
                )
                source = packages / section / f"{slug}.{version}.zip"
                check(
                    not source.is_symlink()
                    and source.resolve().is_relative_to(packages.resolve()),
                    "Package outside reviewed directory",
                )
                with zipfile.ZipFile(source) as z:
                    for entry in z.infolist():
                        if entry.is_dir():
                            continue
                        total += entry.file_size
                        check(
                            total <= 250_000_000
                            and entry.filename.startswith(slug + "/")
                            and not stat.S_ISLNK(entry.external_attr >> 16),
                            "Unsupported package",
                        )
                        out.writestr(
                            "wp-content/" + section + "/" + entry.filename,
                            z.read(entry),
                        )
    data = output.getvalue()
    check(len(data) <= LIMIT, "Content exceeds direct Box upload size")
    validate_content(s, data)
    return data


def validate_content(s, content):
    members = unpack(content)
    if s.get("format") == 2:
        for name, expected in s["software"].items():
            prefix = "wp-content/" + name + "/"
            measured = tree_digest(
                sorted(
                    (k[len(prefix) :], v)
                    for k, v in members.items()
                    if k.startswith(prefix)
                )
            )
            check(
                measured == expected,
                "Reviewed archive does not match the installed files for " + name,
            )
    roots = {k.split("/")[1] + "/" + k.split("/")[2] for k in members}
    check(
        roots
        == {"plugins/" + k for k in s["plugins"]} | {"themes/" + k for k in s["theme"]},
        "Unexpected source package",
    )
    check(
        all("wp-content/plugins/" + entry in members for entry in s["active"]),
        "Missing plugin entry",
    )
    check(
        "wp-content/themes/" + next(iter(s["theme"])) + "/style.css" in members,
        "Missing theme",
    )


class Workspace(Box):
    def __init__(self, origin):
        super().__init__()
        self.namespace = sha(origin.encode())

    def folder(self, *names):
        return super().folder("Scenarios", self.namespace, *names)


def upload(box, s, content):
    validate_content(s, content)
    files = {
        "scenario.json": json.dumps(s, sort_keys=True).encode(),
        "content.zip": content,
    }
    now = dt.datetime.now(dt.UTC)
    name = now.strftime("%Y%m%dT%H%M%SZ-scenario")
    folder = box.folder("Backups", name)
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
