"""Run via python -m ops.import_store with reviewed packages and an existing Fly login."""

import argparse
import io
import json
import subprocess
import tarfile
from pathlib import Path

from companion import PRIVATE
from onboarding import package, validate
from scope import preflight

REMOTE = """set -eu
cd ~/whodunit/app
umask 077
d=$(mktemp -d)
trap 'rm -f -- "$d/scenario.json" "$d/content.zip" "$d/request.json"; rmdir "$d"' EXIT
tar -xzf - -C "$d"
../.venv/bin/python -u -c '
import json,sys
from casebook import execute
from pathlib import Path
folder=Path(sys.argv[1])
origin,text=json.loads((folder/"request.json").read_text())
scenario=json.loads((folder/"scenario.json").read_text())
case=execute(text,scenario=(scenario,(folder/"content.zip").read_bytes(),origin))
print("Scenario",case["id"],case["verdict"])
' "$d"
"""


def prepare(source, origin, packages, complaint):
    if source.stat().st_size > 128000:
        raise ValueError("Invalid export size")
    data = json.loads(source.read_text(encoding="utf-8"))
    validate(data, origin)
    if preflight(complaint) or len(complaint) > 240 or PRIVATE.search(complaint):
        raise ValueError(
            "Enter a checkout or coupon complaint without private information."
        )
    buf = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buf) as t:
        for name, payload in [
            ("request.json", json.dumps([origin, complaint]).encode()),
            ("scenario.json", json.dumps(data).encode()),
            ("content.zip", package(data, packages)),
        ]:
            entry = tarfile.TarInfo(name)
            entry.size = len(payload)
            t.addfile(entry, io.BytesIO(payload))
    return buf.getvalue()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fly", default="flyctl")
    p.add_argument("--org", required=True)
    p.add_argument("--origin", required=True)
    p.add_argument("--packages", type=Path, required=True)
    p.add_argument("--export", type=Path, required=True)
    p.add_argument("--complaint", default="Check guest checkout")
    p.add_argument(
        "--run", action="store_true", help="Transfer reviewed files and use Fly and Box"
    )
    a = p.parse_args()
    bundle = prepare(a.export, a.origin, a.packages, a.complaint)
    print("Reviewed payload size", len(bundle), flush=True)
    if a.run:
        subprocess.run(
            [
                a.fly,
                "sprites",
                "exec",
                "-o",
                a.org,
                "-s",
                "whodunit-agent",
                "--timeout",
                "30m",
                "--stdin",
                "--no-port-forward",
                "--",
                "bash",
                "-lc",
                REMOTE,
            ],
            input=bundle,
            check=True,
        )
