"""Send only the named project files to the demo Sprites via an authenticated local flyctl."""

import argparse
import io
import subprocess
import tarfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {
    "classic-editor": ("1.6.7", "1.7.0"),
    "classic-widgets": ("0.2", "0.3"),
    "simple-page-ordering": ("2.8.0", "2.8.1"),
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("role", choices=["agent", "store"])
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument("--with-fixtures", action="store_true")
    a = p.parse_args()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as t:
        files = [ROOT / "gateway.py"]
        if a.role == "agent":
            files.extend(ROOT.glob("*.py"))
            files.extend((ROOT / "static").glob("*"))
            files.extend((ROOT / "lab").glob("*.py"))
            files.extend((ROOT / "lab").glob("*.php"))
            files.append(ROOT / "wordpress/whodunit/whodunit.php")
            files.append(ROOT / "requirements.txt")
        else:
            files.extend((ROOT / "store").glob("*.py"))
            files.extend((ROOT / "store").glob("*.php"))
            files.extend(
                ROOT / name
                for name in ("snapshots.py", "lab/trees.py", "lab/measure.py")
            )
        for f in sorted(set(files)):
            if f.is_file() and not f.is_symlink():
                t.add(f, arcname=f.relative_to(ROOT).as_posix(), recursive=False)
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
