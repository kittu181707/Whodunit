"""Read only complete backup pairs. Treat every archive member as untrusted."""

import io
import json
import re
import stat
import zipfile
from pathlib import Path

from gateway import LIMIT, sha
from lab.trees import tree_digest

STAMP = re.compile(r"\d{8}T\d{6}Z-(good|current|broken)")
ROOT = Path(__file__).parent


def read_pair(box):
    entries = sorted(
        [
            r
            for r in box.items(box.folder("Backups"))
            if r["type"] == "folder" and STAMP.fullmatch(r["name"])
        ],
        key=lambda i: i["name"],
        reverse=True,
    )
    result = []
    for row in entries:
        if result and not row["name"].endswith("-good"):
            continue
        items = {i["name"]: i for i in box.items(row["id"]) if i["type"] == "file"}
        if "manifest.json" not in items:
            continue
        m = json.loads(box.get(items["manifest.json"]["id"], 128_000))
        if not row["name"].endswith("-" + m["label"]):
            raise ValueError("Incorrect label")
        for group in (m["plugins"], m["theme"]):
            if not isinstance(group, dict) or not all(
                re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", s)
                for pair in group.items()
                for s in pair
            ):
                raise ValueError("Invalid manifest")
        if len(m["theme"]) != 1 or len(m["plugins"]) > 64:
            raise ValueError("Unsupported manifest")
        files = {}
        for key in ("db.sql", "content.zip"):
            meta = m["files"][key]
            size = int(meta["bytes"])
            if not 0 < size <= LIMIT or size != items[key]["size"]:
                raise ValueError("Wrong size")
            b = box.get(items[key]["id"], size)
            if len(b) != size or sha(b) != meta["sha256"]:
                raise ValueError("Backup checksum mismatch")
            files[key] = b
        result.append(Snapshot(row["name"], row["id"], m, files))
        if len(result) == 2:
            return result[1], result[0]
        if m["label"] == "good":
            return result[0], result[0]
    raise ValueError("No completed backup pair")


def unpack(raw):
    members = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if (
            len(z.infolist()) > 30000
            or sum(i.file_size for i in z.infolist()) > 250_000_000
        ):
            raise ValueError("Archive exceeds lab capacity")
        for info in z.infolist():
            name = info.filename
            if (
                not name.startswith(("wp-content/plugins/", "wp-content/themes/"))
                or "\\" in name
                or ":" in name
                or any(part in (".", "..", "") for part in name.rstrip("/").split("/"))
                or name in members
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise ValueError("Unsafe archive member")
            if not info.is_dir():
                members[name] = z.read(info)
    return members


class Snapshot:
    def __init__(self, name, folder, manifest, files):
        self.name, self.folder, self.m = name, folder, manifest
        self.db = files["db.sql"]
        self.members = unpack(files["content.zip"])


def diff(good, current):
    old, new = good.m, current.m
    changes = []
    for key, v in new["plugins"].items():
        if key not in old["plugins"] or v == old["plugins"][key]:
            continue
        u = new.get("updates", {}).get(key, {})
        observed = (
            u.get("migration")
            if (u.get("from"), u.get("to")) == (old["plugins"][key], v)
            else None
        )
        if new.get("schema") != old.get("schema") and not any(
            x.get("migration") for x in new.get("updates", {}).values()
        ):
            observed = None
        changes.append(
            {
                "slug": key,
                "old": old["plugins"][key],
                "new": v,
                "migration": observed,
                "status": "pending",
            }
        )
    return changes


def compatible(good, current):
    return (
        set(good.m["plugins"]) == set(current.m["plugins"])
        and sorted(good.m["active"]) == sorted(current.m["active"])
        and all(good.m[k] == current.m[k] for k in ("theme", "wordpress", "php"))
    )


def bundle(snapshot, good, swap, kind, baseline=None, installed=None):
    cfg = {k: snapshot.m[k] for k in ("active", "theme", "wordpress", "php")}
    cfg.update(
        plugins=dict(snapshot.m["plugins"]), kind=kind, baseline=baseline, reuse={}
    )
    members = snapshot.members.copy()
    for slug in swap:
        prefix = f"wp-content/plugins/{slug}/"
        for name in list(members):
            if name.startswith(prefix):
                del members[name]
        prior = {k: b for k, b in good.members.items() if k.startswith(prefix)}
        if not prior:
            raise ValueError("Missing previous plugin files")
        members.update(prior)
        cfg["plugins"][slug] = good.m["plugins"][slug]
    # The golden checkpoint is an optimization only. No identity-based exceptions.
    for path, digest in (installed or {}).items():
        names = sorted(key for key in members if key.startswith(path + "/"))
        if names and tree_digest((key, members[key]) for key in names) == digest:
            cfg["reuse"][path] = digest
            for key in names:
                del members[key]
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for key, b in members.items():
            z.writestr(key, b)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("config.json", json.dumps(cfg))
        z.writestr("db.sql", snapshot.db)
        z.writestr("files.zip", data.getvalue())
        for name in ["load.py", "verify.py", "measure.py", "catalog.php"]:
            z.write(ROOT / "lab" / name, name)
    return out.getvalue()
