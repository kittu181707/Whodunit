"""Run the export or recovery smoke test only on an exclusively reserved lab."""

import argparse
import io
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def exercise(a):
    def call(args, data=None):
        subprocess.run(
            [a.fly, "sprites", args[0], "-o", a.org, "-s", "whodunit-lab", *args[1:]],
            input=data,
            check=True,
            timeout=240,
        )

    def reset():
        call(["exec", "--no-port-forward", "--", "/bin/true"])
        call(["restore", "--yes", "v1"])

    buf = io.BytesIO()
    script = "live_" + ("recovery" if a.test == "crash" else a.test) + ".py"
    with tarfile.open(mode="w:gz", fileobj=buf) as archive:
        for file in [
            *(ROOT / "lab").glob("*.py"),
            *(ROOT / "lab").glob("*.php"),
            ROOT / "tests" / script,
            ROOT / "wordpress/whodunit/whodunit.php",
        ]:
            archive.add(file, arcname=file.name)
        if a.test in ("recovery", "crash"):
            for file in [
                *(ROOT / "store").glob("*.py"),
                ROOT / "gateway.py",
                ROOT / "snapshots.py",
                *(ROOT / "lab").glob("*.py"),
            ]:
                archive.add(file, arcname=file.relative_to(ROOT).as_posix())
    reset()
    try:
        call(
            [
                "exec",
                "--stdin",
                "--no-port-forward",
                "--",
                "bash",
                "-lc",
                "mkdir -p ~/whodunit/trial && cd ~/whodunit/trial && tar -xzf - && ../.venv/bin/python "
                + script
                + (" --crash" if a.test == "crash" else ""),
            ],
            buf.getvalue(),
        )
    finally:
        reset()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("test", choices=["export", "recovery", "crash"])
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument("--exclusive-disposable-lab", required=True, action="store_true")
    exercise(p.parse_args())
