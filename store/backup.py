"""Run python3 -m store.backup from the demo store's app directory."""

import argparse
import datetime as dt
import io
import json
import subprocess
import zipfile
from pathlib import Path

from gateway import LIMIT, Box, sha

SITE = Path("/home/sprite/whodunit/site")


def run(*args):
    return subprocess.check_output(args, cwd=SITE, timeout=100)


def wp(*args):
    return run("wp", *args).decode().strip()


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
    return {
        p["name"]: p
        for p in json.loads(
            wp(
                "plugin",
                "list",
                "--skip-update-check",
                "--fields=name,status,version",
                "--format=json",
            )
        )
        if p["status"] in ("active", "inactive")
    }


def upgrade(files):
    changes = {}
    for f in files:
        before = plugins()
        old = schema()
        wp("plugin", "install", str(f.resolve()), "--force")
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


def backup(label, updates):
    stamp = dt.datetime.now(dt.UTC)
    name = stamp.strftime("%Y%m%dT%H%M%SZ-") + label
    p = plugins()
    theme = wp("option", "get", "stylesheet")
    manifest = {
        "timestamp": stamp.isoformat(),
        "label": label,
        "wordpress": wp("core", "version"),
        "php": run("php", "-r", "echo PHP_VERSION;").decode(),
        "plugins": {k: r["version"] for k, r in p.items()},
        "active": [k for k, r in p.items() if r["status"] == "active"],
        "theme": {theme: wp("theme", "get", theme, "--field=version")},
        "updates": updates,
        "schema": schema(),
        "files": {},
    }
    data = {
        "db.sql": run(
            "mariadb-dump",
            "--single-transaction",
            "--skip-lock-tables",
            "--skip-comments",
            "--no-tablespaces",
            "--hex-blob",
            "whodunit",
        ),
        "content.zip": archive(theme),
    }
    if any(len(b) > LIMIT for b in data.values()):
        raise ValueError("Box direct upload limit")
    box = Box()
    folder = box.folder("Backups", name)
    print(name, folder, manifest["plugins"], flush=True)
    for file, body in data.items():
        manifest["files"][file] = {"bytes": len(body), "sha256": sha(body)}
        print(file, len(body), box.put(folder, file, body), flush=True)
    body = json.dumps(manifest, indent=2).encode()
    print(
        "manifest.json", len(body), box.put(folder, "manifest.json", body), flush=True
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("label", choices=["good", "broken", "current"])
    p.add_argument("--upgrade", nargs="+", type=Path)
    a = p.parse_args()
    backup(a.label, upgrade(a.upgrade or []))
