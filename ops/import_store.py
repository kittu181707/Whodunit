"""Run via python -m ops.import_store with reviewed packages and an existing Fly login."""

import argparse
import hashlib
import io
import json
import secrets
import subprocess
import tarfile
import tempfile
from pathlib import Path

from companion import PRIVATE
from onboarding import package, validate
from scope import preflight

REMOTE = """set -eu
cd ~/whodunit/app
umask 077
d=$1
cd "$d"
printf '%s  bundle.tgz\\n' "$2" | sha256sum --check --status
tar -xzf bundle.tgz
cd ~/whodunit/app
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


def transfer(a, bundle):
    """Stage a complete, owner-only file before allowing a Box write."""
    fly = [a.fly, "sprites"]
    target = ["-o", a.org, "-s", "whodunit-agent"]
    directory = "/tmp/whodunit-import-" + secrets.token_hex(16)

    def execute(script, *values, timeout=90):
        subprocess.run(
            [
                *fly,
                "exec",
                *target,
                "--timeout",
                str(timeout) + "s",
                "--no-port-forward",
                "--",
                "bash",
                "-lc",
                script,
                "import",
                directory,
                *values,
            ],
            check=True,
            timeout=timeout + 30,
        )

    execute('umask 077 && mkdir -- "$1"')
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.tgz"
            path.write_bytes(bundle)
            subprocess.run(
                [*fly, "file", "push", *target, str(path), directory + "/bundle.tgz"],
                check=True,
                timeout=240,
            )
        execute(REMOTE, hashlib.sha256(bundle).hexdigest(), timeout=1800)
    finally:
        execute(
            'cd "$1" && rm -f -- bundle.tgz scenario.json content.zip request.json && rmdir "$1"'
        )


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
        transfer(a, bundle)
