"""Run python3 -m store.backup from the demo store's app directory."""

import argparse
import datetime as dt
import io
import json
import subprocess
import zipfile
from pathlib import Path

from agent.gateway import LIMIT, Box, sha
from store.inventory import plugin_inventory, settings, versions

SITE = Path("/home/sprite/whodunit/site")


def run(*args):
    return subprocess.check_output(args, cwd=SITE, timeout=100)


def schema():
    # Detect structural migrations even when the plugin does not keep a version option.
    return sha(
        run(
            "mariadb",
            "whodunit",
            "-NB",
            "-e",
            """SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,EXTRA
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,ORDINAL_POSITION;
        SELECT TABLE_NAME,INDEX_NAME,SEQ_IN_INDEX,COLUMN_NAME,NON_UNIQUE FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,INDEX_NAME,SEQ_IN_INDEX;
        SELECT option_name,option_value FROM wp_options WHERE option_name REGEXP '(db|schema)_version$' ORDER BY option_name;""",
        )
    )


def plugins():
    return plugin_inventory(SITE, settings(run)[1])


def upgrade(files):
    changes = {}
    for f in files:
        before = plugins()
        old = schema()
        run("wp", "plugin", "install", str(f.resolve()), "--force")
        after = plugins()
        changed = [
            k
            for k in after
            if k in before and before[k]["version"] != after[k]["version"]
        ]
        if set(before) != set(after) or len(changed) != 1:
            raise ValueError("Expected one version update per package")
        key = changed[0]
        if before[key]["status"] != after[key]["status"]:
            raise ValueError("An update changed activation")
        changes[key] = {
            "from": before[key]["version"],
            "to": after[key]["version"],
            "migration": schema() != old,
        }
        print(key, changes[key], flush=True)
    return changes


def archive(theme):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for root in (SITE / "wp-content/plugins", SITE / "wp-content/themes" / theme):
            for path in sorted(root.rglob("*")):
                if path.is_symlink():
                    raise ValueError("Symlink in backup")
                if path.is_file():
                    z.write(path, path.relative_to(SITE).as_posix())
    return output.getvalue()


def dump():
    return run(
        "mariadb-dump",
        "--single-transaction",
        "--skip-lock-tables",
        "--skip-comments",
        "--no-tablespaces",
        "--hex-blob",
        "whodunit",
    )


def backup(label, updates):
    stamp = dt.datetime.now(dt.UTC)
    name = stamp.strftime("%Y%m%dT%H%M%SZ-") + label
    theme, active = settings(run)
    p = plugin_inventory(SITE, active)
    wordpress, theme_version = versions(SITE, theme)
    observed = SITE.parent / "update-observation.json"
    if not updates and observed.exists():
        observation = json.loads(observed.read_text())
        if observation["schema"] == schema() and observation["archive"] == sha(
            archive(theme)
        ):
            updates = observation["changes"]
    manifest = {
        "timestamp": stamp.isoformat(),
        "label": label,
        "wordpress": wordpress,
        "php": run("php", "-r", "echo PHP_VERSION;").decode(),
        "plugins": {k: r["version"] for k, r in p.items()},
        "active": [k for k, r in p.items() if r["status"] == "active"],
        "theme": {theme: theme_version},
        "updates": updates,
        "schema": schema(),
        "files": {},
    }
    data = {
        "db.sql": dump(),
        "content.zip": archive(theme),
    }
    if any(len(b) > LIMIT for b in data.values()):
        raise ValueError("Box direct upload limit")
    box = Box()
    folder = box.folder("Backups", name)
    print(name, folder, manifest["plugins"], flush=True)
    if any(box.items(folder)):
        raise RuntimeError("Backup destination is already in use")
    for file, body in data.items():
        manifest["files"][file] = {"bytes": len(body), "sha256": sha(body)}
        print(file, len(body), box.put(folder, file, body), flush=True)
    body = json.dumps(manifest, indent=2).encode()
    print(
        "manifest.json", len(body), box.put(folder, "manifest.json", body), flush=True
    )
    return {"folder": folder, "manifest_sha256": sha(body)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "label", nargs="?", default="current", choices=["good", "broken", "current"]
    )
    p.add_argument("--upgrade", nargs="+", type=Path)
    a = p.parse_args()
    backup(a.label, upgrade(a.upgrade or []))
