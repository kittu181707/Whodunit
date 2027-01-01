"""Read only complete backup pairs. Treat every archive member as untrusted."""

import io
import json
import re
import stat
import zipfile
from pathlib import Path

from agent.gateway import LIMIT, sha
from lab.measure import checked_choice, checked_totals, stages
from lab.trees import tree_digest

STAMP = re.compile(r"\d{8}T\d{6}Z(?:-[a-zA-Z0-9._-]+)?")
ROOT = Path(__file__).parents[1]


def request_mismatch(case):
    """Independently bind a named request to the actual first cart."""
    wanted = case.get("wanted") or {}
    if not wanted.get("product") and not wanted.get("coupon"):
        return None
    rows = case.get("runs") or []
    first = rows[0] if rows else {}
    selection = first.get("selection") or {}
    named = first.get("named") or {}
    for key, field in (("product", "name"), ("coupon", "coupon")):
        value = wanted.get(key)
        if value and (
            named.get(key) is not True
            or str(selection.get(field) or "").strip().casefold()
            != value.strip().casefold()
        ):
            return f"No {key} matched “{value}”. Check the exact {key} and try again."
    if any(
        row.get("selection") != selection
        for row in rows
        if row.get("outcome") in ("pass", "fail")
    ):
        return "The selected cart changed between attempts."
    return None


def checkout_record(case):
    """Keep the two unmodified trials separate from controls and reversions."""
    rows = [r for r in case["runs"] if r["config"] == "Latest"]
    if not rows or not case.get("manifest_sha256") or request_mismatch(case):
        return None
    return {
        "case": case["id"],
        "folder": case["backups"][1],
        "manifest_sha256": case["manifest_sha256"],
        "name": case["current"],
        "baseline": case.get("baseline"),
        "runs": rows,
    }


def passed(record):
    """Only repeated, matching verifier observations can qualify a backup."""
    try:
        control = record["baseline"]
        choice = checked_choice(control["selection"])
        totals = checked_totals(choice, control["totals"])
        rows = record["runs"]
        return len(rows) == 2 and all(
            r["config"] == "Latest"
            and r["backup"] == record["name"]
            and r["reverted"] == []
            and r["attempt"] == number
            and r["outcome"] == "pass"
            and r["step"] == "Place order"
            and r["steps"] == stages(choice)
            and r["selection"] == choice
            and r["total"] == totals["receipt"]
            and r["totals"] == totals
            for number, r in enumerate(rows, 1)
        )
    except (TypeError, KeyError, ValueError):
        return False


def checks(box):
    # A failed recheck supersedes an earlier result for that same snapshot.
    latest = {}
    for item in box.items(box.folder("Checks")):
        match = re.fullmatch(r"(\d+)-(\d{8}T\d{6}Z-[0-9a-f]{4})\.json", item["name"])
        if item["type"] == "file" and match:
            folder, case_id = match.groups()
            if folder not in latest or case_id > latest[folder][0]:
                latest[folder] = (case_id, item["id"])
    return latest


def proof(box, check, row, digest):
    case_id, file_id = check
    try:
        record = json.loads(box.get(file_id, 128_000))
    except ValueError:
        return None
    if (
        isinstance(record, dict)
        and record.get("case") == case_id
        and record.get("folder") == row["id"]
        and record.get("name") == row["name"]
        and record.get("manifest_sha256") == digest
        and passed(record)
    ):
        return case_id
    return None


def download(box, row, items, raw):
    m = json.loads(raw)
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
    for key in ("scenario.json" if m.get("scenario") else "db.sql", "content.zip"):
        meta = m["files"][key]
        size = int(meta["bytes"])
        if not 0 < size <= LIMIT or size != items[key]["size"]:
            raise ValueError("Wrong size")
        b = box.get(items[key]["id"], size)
        if len(b) != size or sha(b) != meta["sha256"]:
            raise ValueError("Backup checksum mismatch")
        files[key] = b
    snapshot = Snapshot(row["name"], row["id"], m, files)
    snapshot.digest = sha(raw)
    return snapshot


def read_pair(box, requested=None):
    """Choose by backup time, never by a label or by the time a check ran."""
    entries = sorted(
        (
            r
            for r in box.items(box.folder("Backups"))
            if r["type"] == "folder" and STAMP.fullmatch(r["name"])
        ),
        key=lambda r: (r["name"][:16], int(r["id"])),
        reverse=True,
    )
    checked = checks(box)
    current = None
    for row in entries:
        folder = row["id"]
        if current is None and requested and folder != requested["folder"]:
            continue
        if current is not None and folder not in checked:
            continue
        items = {i["name"]: i for i in box.items(folder) if i["type"] == "file"}
        if not {"manifest.json", "content.zip"} <= items.keys() or not (
            {"db.sql", "scenario.json"} & items.keys()
        ):
            if current is None and requested:
                raise ValueError("Requested backup is incomplete")
            continue
        raw = box.get(items["manifest.json"]["id"], 128_000)
        digest = sha(raw)
        if current is None:
            if requested and digest != requested["manifest_sha256"]:
                raise ValueError("Requested backup changed")
            current = download(box, row, items, raw)
        if folder not in checked:
            continue
        verified = proof(box, checked[folder], row, digest)
        if verified:
            reference = (
                current if folder == current.folder else download(box, row, items, raw)
            )
            reference.verified_by = verified
            return reference, current
    if current is None:
        raise ValueError("No completed backup found")
    return None, current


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
        self.db = None if manifest.get("scenario") else files["db.sql"]
        if self.db is None:
            self.scenario = json.loads(files["scenario.json"])
        self.members = unpack(files["content.zip"])


def software_trees(snapshot, section):
    """Compare software, including code under cache-like paths, never archive timestamps."""
    groups = {}
    for path, data in getattr(snapshot, "members", {}).items():
        base = "wp-content/" + section + "/"
        if not path.startswith(base):
            continue
        root, sep, rest = path[len(base) :].partition("/")
        slug = root if sep else root.removesuffix(".php")
        name = (rest or root).lower()
        parts = name.split("/")
        # Narrow exclusions. Executable, stylesheet, template and config changes
        # remain visible even in a directory called cache.
        if name.endswith((".log", ".tmp", ".swp", ".pyc")) or parts[-1] in {
            ".ds_store",
            "thumbs.db",
        }:
            continue
        if set(parts[:-1]) & {
            "cache",
            ".cache",
            "logs",
            "tmp",
            "transients",
        } and name.endswith((".cache", ".txt", ".dat", ".gz", ".json")):
            continue
        groups.setdefault(slug, []).append((path, data))
    return {slug: tree_digest(sorted(entries)) for slug, entries in groups.items()}


def diff(good, current):
    old, new = good.m, current.m
    changes = []
    before, after = software_trees(good, "plugins"), software_trees(current, "plugins")
    for key, v in new["plugins"].items():
        same = v == old["plugins"].get(key)
        if same and before.get(key) == after.get(key):
            continue
        u = new.get("updates", {}).get(key, {})
        observed = (
            u.get("migration")
            if (u.get("from"), u.get("to")) == (old["plugins"].get(key), v)
            else None
        )
        if new.get("schema") != old.get("schema") and not any(
            x.get("migration") for x in new.get("updates", {}).values()
        ):
            observed = None
        changes.append(
            {
                "slug": key,
                "change": "added"
                if key not in old["plugins"]
                else "content"
                if same
                else "updated",
                **(
                    {"before_sha256": before.get(key), "after_sha256": after.get(key)}
                    if same
                    else {}
                ),
                "old": old["plugins"].get(key),
                "new": v,
                "migration": None if same else observed,
                "status": "pending",
            }
        )
    return changes


def unsupported_changes(good, current):
    if good is None:
        return []
    old, new = good.m, current.m
    reasons = []
    for k, label in (("wordpress", "WordPress"), ("php", "PHP"), ("theme", "theme")):
        if old.get(k) != new.get(k):
            reasons.append(f"{label} {old.get(k)} -> {new.get(k)}")
    if old.get("theme") == new.get("theme") and software_trees(
        good, "themes"
    ) != software_trees(current, "themes"):
        reasons.append("theme files changed: " + ", ".join(old.get("theme", {})))
    reasons.extend(
        "removed plugin " + slug
        for slug in sorted(old["plugins"].keys() - new["plugins"].keys())
    )
    reasons.extend(
        "activation changed for " + slug
        for slug in sorted(
            (set(old.get("active", [])) ^ set(new.get("active", [])))
            & old["plugins"].keys()
            & new["plugins"].keys()
        )
    )
    return reasons


def compatible(good, current):
    return not unsupported_changes(good, current)


def bundle(snapshot, good, swap, kind, baseline=None, installed=None, wanted=None):
    cfg = {k: snapshot.m[k] for k in ("active", "theme", "wordpress", "php")}
    cfg.update(
        plugins=dict(snapshot.m["plugins"]), kind=kind, baseline=baseline, reuse={}
    )
    if wanted and not baseline:
        cfg["wanted"] = wanted
    members = snapshot.members.copy()
    cfg["removed"] = []
    for slug in swap:
        if slug not in cfg["plugins"]:
            raise ValueError("Unknown plugin")
        root = f"wp-content/plugins/{slug}"

        def matches(path, root=root):
            return path.startswith(root + "/") or path == root + ".php"

        targets = [path for path in members if matches(path)]
        if not targets:
            raise ValueError("Missing plugin files")
        for path in targets:
            del members[path]
        if slug not in good.m["plugins"]:
            del cfg["plugins"][slug]
            cfg["active"] = [p for p in cfg["active"] if p != slug]
            cfg["removed"].append(slug)
            continue
        prior = {k: b for k, b in good.members.items() if matches(k)}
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
        if snapshot.m.get("scenario"):
            cfg["scenario"] = True
            cfg["classic"] = snapshot.scenario.get("checkout") == "classic"
            z.writestr("scenario.json", json.dumps(snapshot.scenario))
            z.write(ROOT / "lab" / "scenario.php", "scenario.php")
        else:
            z.writestr("db.sql", snapshot.db)
        z.writestr("config.json", json.dumps(cfg))
        z.writestr("files.zip", data.getvalue())
        for name in ["load.py", "verify.py", "measure.py", "catalog.php"]:
            z.write(ROOT / "lab" / name, name)
    return out.getvalue()
