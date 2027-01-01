"""Send only the named project files to the demo Sprites via an authenticated local flyctl."""

import argparse
import io
import subprocess
import tarfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
# Keep existing Fly services, scheduled commands and installed desktop clients
# working when a Sprite upgrades from the original flat directory layout.
ENTRYPOINTS = {
    "server.py": "from agent.server import app, cases\n",
    "companion.py": "from agent.companion import owner_feed\n",
    "casebook.py": (
        "from agent.casebook import execute, main\n"
        "if __name__ == '__main__':\n    main()\n"
    ),
    "receipts.py": (
        "import sys\nfrom agent.receipts import sync\n"
        "if __name__ == '__main__':\n    sync(sys.argv[1])\n"
    ),
}
FILES = {
    "agent": (
        "agent/*.py",
        "agent/static/*",
        "lab/*.py",
        "lab/*.php",
        "wordpress/whodunit/whodunit.php",
        "requirements.txt",
    ),
    "store": (
        "store/*.py",
        "store/*.php",
        "agent/__init__.py",
        "agent/gateway.py",
        "agent/snapshots.py",
        "lab/trees.py",
        "lab/measure.py",
    ),
}
PAIRS = {
    "classic-editor": ("1.6.7", "1.7.0"),
    "classic-widgets": ("0.2", "0.3"),
    "simple-page-ordering": ("2.8.0", "2.8.1"),
}


def add_runtime(archive, role):
    for pattern in FILES[role]:
        files = sorted(ROOT.glob(pattern))
        if not files:
            raise FileNotFoundError(pattern)
        for path in files:
            if path.is_file() and not path.is_symlink():
                archive.add(
                    path, arcname=path.relative_to(ROOT).as_posix(), recursive=False
                )
    if role == "agent":
        for name, source in ENTRYPOINTS.items():
            data = source.encode("utf-8")
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("role", choices=FILES)
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument("--with-fixtures", action="store_true")
    a = p.parse_args()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as t:
        add_runtime(t, a.role)
        if a.with_fixtures:
            if a.role != "store":
                p.error("Install the demo packages on the store only.")
            for slug, versions in PAIRS.items():
                for label, version in zip(("good", "broken"), versions):
                    name = f"{slug}.{version}.zip"
                    with urlopen(
                        "https://downloads.wordpress.org/plugin/" + name, timeout=35
                    ) as r:
                        data = r.read()
                    if not data.startswith(b"PK"):
                        raise ValueError(name)
                    print(name, len(data), flush=True)
                    member = tarfile.TarInfo(f"fixtures/{label}/{name}")
                    member.size = len(data)
                    t.addfile(member, io.BytesIO(data))
    subprocess.run(
        [
            a.fly,
            "sprites",
            "exec",
            "-o",
            a.org,
            "-s",
            "whodunit-" + a.role,
            "--stdin",
            "--no-port-forward",
            "--",
            "bash",
            "-lc",
            "set -eu; mkdir -p /home/sprite/whodunit/app; cd /home/sprite/whodunit/app; tar -xzf -",
        ],
        input=payload.getvalue(),
        check=True,
    )


if __name__ == "__main__":
    main()
