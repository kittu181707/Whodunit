"""Temporary lab-only WordPress onboarding. Requires approval to sign in and restore."""

import argparse
import io
import json
import subprocess
import tarfile
import time
import zipfile
from pathlib import Path

from onboarding import validate
from ops.import_store import prepare

ROOT = Path(__file__).resolve().parents[1]


def exercise(a):
    def call(cmd, data=None):
        return subprocess.run(
            [a.fly, "sprites", *cmd, "-o", a.org]
            if cmd[0] == "info"
            else [
                a.fly,
                "sprites",
                cmd[0],
                "-o",
                a.org,
                "-s",
                "whodunit-lab",
                *cmd[1:],
            ],
            input=data,
            check=True,
            stdout=subprocess.PIPE if cmd[0] == "info" else None,
            timeout=260,
        )

    def reset():
        for attempt in range(3):
            try:
                call(["exec", "--no-port-forward", "--", "/bin/true"])
                call(["restore", "--yes", "v1"])
                return
            except subprocess.CalledProcessError:
                if attempt == 2:
                    raise
                time.sleep(5)

    info = json.loads(call(["info", "whodunit-lab", "--json"]).stdout)
    origin = info["url"].rstrip("/")
    if (
        info["name"] != "whodunit-lab"
        or info.get("url_settings", {}).get("auth") != "sprite"
        or origin != a.origin
        or not a.origin.startswith("https://")
    ):
        raise RuntimeError("Expected the current private lab origin")
    subprocess.run(
        [
            a.fly,
            "sprites",
            "exec",
            "-o",
            a.org,
            "-s",
            "whodunit-agent",
            "--no-port-forward",
            "--",
            "bash",
            "-lc",
            "set -e; cd ~/whodunit/app; ../.venv/bin/python -c 'from casebook import exclusive\nwith exclusive(): print(\"Lab free at preflight\")'",
        ],
        check=True,
        timeout=90,
    )
    a.out.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(a.exporter) as plugin:
        name = "whodunit/whodunit.php"
        if (
            plugin.namelist() != [name]
            or plugin.read(name) != (ROOT / "wordpress" / name).read_bytes()
        ):
            raise ValueError("Unexpected exporter")
    buf = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buf) as t:
        t.add(ROOT / "tests/live_wp_admin.py", arcname="admin.py")
        t.add(a.exporter, arcname="whodunit.zip")
    reset()
    try:
        call(
            [
                "exec",
                "--timeout",
                "4m",
                "--stdin",
                "--no-port-forward",
                "--",
                "bash",
                "-lc",
                'set -eu; mkdir -p ~/whodunit/trial; cd ~/whodunit/trial; tar -xzf -; ../.venv/bin/python -u admin.py "$1"',
                "test",
                origin.removeprefix("https://"),
            ],
            buf.getvalue(),
        )
        call(
            [
                "exec",
                "--no-port-forward",
                "--",
                "bash",
                "-lc",
                "cd ~/whodunit/trial/reviewed && tar -cf ../reviewed.tar initial.json changed.json plugins themes",
            ]
        )
        target = a.out / "reviewed.tar"
        call(["file", "pull", "whodunit/trial/reviewed.tar", str(target)])
        with tarfile.open(target) as review:
            if any(not (m.isfile() or m.isdir()) for m in review.getmembers()):
                raise ValueError("Unsupported item")
            review.extractall(a.out, filter="data")
    finally:
        reset()
    for label in ("initial", "changed"):
        source = a.out / (label + ".json")
        validate(json.loads(source.read_text()), origin)
        print(
            label,
            "checked",
            len(prepare(source, origin, a.out, "Guest checkout fails")),
            "bytes",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--fly", default="flyctl")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--exporter", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--approved-disposable-login-and-reset", action="store_true", required=True
    )
    exercise(parser.parse_args())
