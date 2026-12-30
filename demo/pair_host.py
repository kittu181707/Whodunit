"""Set the external origin before WordPress defines asset URLs on a private demo Sprite."""

import argparse
import os
import re
import stat

from store.backup import SITE, run


def configure(host, source):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,100}\.sprites\.app", host):
        raise ValueError("Expected private Sprite hostname")
    opening = b"<?php"
    marker = b"/* Paper House private origin */"
    if (
        not source.startswith(opening)
        or marker in source
        or any(k in source for k in (b"WP_HOME", b"WP_SITEURL"))
    ):
        raise ValueError("Requires an unmodified demo config")
    block = f"""
/* Paper House private origin */
if (PHP_SAPI !== 'cli' && ($_SERVER['HTTP_HOST'] ?? '') === '{host}') {{
    $_SERVER['HTTPS'] = 'on';
    define('WP_HOME', 'https://{host}');
    define('WP_SITEURL', 'https://{host}');
}}
"""
    return opening + block.encode() + source[len(opening) :]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("hostname")
    args = parser.parse_args()
    if (
        run("wp", "option", "get", "home").strip() != b"http://127.0.0.1:8080"
        or run("wp", "option", "get", "paper_house_hostname").decode().strip()
        != args.hostname
    ):
        raise SystemExit("Pair the demo hostname first")
    target = SITE / "wp-config.php"
    if target.is_symlink():
        raise SystemExit("Unexpected config")
    original = target.read_bytes()
    data = configure(args.hostname, original)
    path = SITE.parent / "config-staging.php"
    os.umask(0o077)
    with path.open("xb") as f:
        f.write(data)
    try:
        run("php", "-l", str(path))
        if original != target.read_bytes():
            raise ValueError("Config changed")
        path.chmod(stat.S_IMODE(target.stat().st_mode))
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)
    print("Private storefront origin paired. Loopback retained for CLI.")
