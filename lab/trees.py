"""Compare every plugin and theme directory by content, regardless of its name or version."""

import hashlib
import json
from pathlib import Path


def tree_digest(entries):
    digest = hashlib.sha256()
    for name, data in entries:
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return digest.hexdigest()


def installed(site):
    result = {}
    for section in ("plugins", "themes"):
        for root in (site / "wp-content" / section).iterdir():
            if root.is_dir() and not root.is_symlink():
                entries = sorted(root.rglob("*"), key=lambda path: path.as_posix())
                if not any(path.is_symlink() for path in entries):
                    result[root.relative_to(site).as_posix()] = tree_digest(
                        (path.relative_to(site).as_posix(), path.read_bytes())
                        for path in entries
                        if path.is_file()
                    )
    return result


if __name__ == "__main__":
    print(json.dumps(installed(Path.home() / "whodunit/site")))
