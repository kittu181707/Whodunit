"""Install one checked archive in a fresh v1 lab, as the unprivileged sprite user."""

import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent / "site"
BASE = "http://127.0.0.1:8080"


def run(*argv, **kwargs):
    return (
        subprocess.check_output(argv, cwd=SITE, timeout=50, **kwargs).decode().strip()
    )


def wp(*args):
    return run("wp", "--skip-plugins", "--skip-themes", *args)


def main():
    cfg = json.loads((HERE / "config.json").read_text())
    runtime = wp("core", "version"), run("php", "-r", "echo PHP_VERSION;")
    # A connected shop may run other versions. The agent reports the difference.
    if not cfg.get("scenario") and runtime != (cfg["wordpress"], cfg["php"]):
        raise ValueError("Runtime version mismatch")
    run("mariadb-admin", "--silent", "ping")
    for rel, expected in cfg["reuse"].items():
        h = hashlib.sha256()
        root = SITE / rel
        for path in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
            if path.is_file():
                h.update(
                    path.relative_to(SITE).as_posix().encode()
                    + b"\0"
                    + hashlib.sha256(path.read_bytes()).digest()
                )
        if h.hexdigest() != expected:
            raise ValueError("Golden file checksum mismatch")
    for path in (SITE / "wp-content/plugins").iterdir():
        if path.relative_to(SITE).as_posix() not in cfg["reuse"]:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    scenario = (
        json.loads((HERE / "scenario.json").read_text())
        if cfg.get("scenario")
        else None
    )
    (theme,) = cfg["theme"]
    # A child theme brings its parent.
    template = scenario.get("template", theme) if scenario else theme
    for name in {theme, template}:
        theme_dir = SITE / "wp-content/themes" / name
        if (
            theme_dir.exists()
            and theme_dir.relative_to(SITE).as_posix() not in cfg["reuse"]
        ):
            if theme_dir.is_symlink():
                raise ValueError("Unexpected theme link")
            shutil.rmtree(theme_dir)
    with zipfile.ZipFile(HERE / "files.zip") as z:
        z.extractall(SITE)
    if scenario:
        wp("option", "update", "stylesheet", theme)
        wp("option", "update", "template", template)
        wp(
            "option",
            "update",
            "active_plugins",
            json.dumps(scenario["active"]),
            "--format=json",
        )
    else:
        run(
            "mariadb",
            "--binary-mode",
            "--local-infile=0",
            "whodunit",
            stdin=(HERE / "db.sql").open("rb"),
        )
    if cfg.get("removed"):
        # Filter the restored option directly. Never call a plugin's uninstall hook.
        active = json.loads(wp("option", "get", "active_plugins", "--format=json"))
        keep = [
            entry
            for entry in active
            if entry.split("/")[0].removesuffix(".php") not in cfg["removed"]
        ]
        wp("option", "update", "active_plugins", json.dumps(keep), "--format=json")
    for opt in ("home", "siteurl"):
        wp("option", "update", opt, BASE)
    wp("config", "set", "WP_HTTP_BLOCK_EXTERNAL", "true", "--raw")
    p = json.loads(
        wp(
            "plugin",
            "list",
            "--fields=name,version,status",
            "--skip-update-check",
            "--format=json",
        )
    )
    if {
        v["name"]: v["version"] for v in p if v["status"] in ("active", "inactive")
    } != cfg["plugins"]:
        raise ValueError("Plugin version mismatch")
    if sorted(v["name"] for v in p if v["status"] == "active") != sorted(cfg["active"]):
        raise ValueError("Activation mismatch")
    theme = wp("option", "get", "stylesheet")
    if {theme: wp("theme", "get", theme, "--field=version")} != cfg["theme"]:
        raise ValueError("Theme version mismatch")
    if cfg.get("scenario"):
        run("wp", "eval-file", str(HERE / "scenario.php"))
    (HERE / "started").touch()
    print("ready", *runtime)


if __name__ == "__main__":
    main()
