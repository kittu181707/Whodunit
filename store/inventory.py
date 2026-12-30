"""Read store inventory without bootstrapping WordPress or executing plugin PHP."""

import json
import re
import subprocess

OPTIONS = """SELECT option_name, HEX(option_value) FROM wp_options
             WHERE option_name IN ('active_plugins', 'stylesheet')"""
# Decode the serialized WordPress string array with PHP's native format parser.
# No WP bootstrap, class loading, site code or database connection.
DECODE = """
$items = unserialize(stream_get_contents(STDIN), ['allowed_classes'=>false, 'max_depth'=>2]);
if (!is_array($items) || count(array_filter($items, 'is_string')) !== count($items)) exit(1);
echo json_encode(array_values($items), JSON_THROW_ON_ERROR);
"""


def settings(query):
    values = {}
    for line in query("mariadb", "whodunit", "-NB", "-e", OPTIONS).splitlines():
        key, value = line.split(b"\t", 1)
        values[key] = bytes.fromhex(value.decode("ascii"))
    theme = values[b"stylesheet"].decode()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", theme):
        raise ValueError("Invalid theme directory")
    active = json.loads(
        subprocess.check_output(
            ["php", "-n", "-r", DECODE], input=values[b"active_plugins"], timeout=10
        )
    )
    return theme, set(active)


def headers(path):
    # Match WordPress get_file_data() within the first 8 KiB.
    if path.is_symlink():
        raise ValueError("Symlink in inventory")
    with path.open("rb") as stream:
        text = stream.read(8192).decode("utf-8", errors="replace").replace("\r", "\n")
    result = {}
    for key in ("Plugin Name", "Version"):
        match = re.search(
            r"^(?:[ \t]*<\?(?:php)?)?[ \t/*#@]*" + key + r":(.*)$",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
        if match:
            result[key] = re.split(r"\s*(?:\*/|\?>)", match[1], 1)[0].strip()
    return result


def plugin_inventory(site, active):
    root = site / "wp-content/plugins"
    if root.is_symlink():
        raise ValueError("Symlink in inventory")
    result = {}
    seen = set()
    for entry in sorted(root.iterdir()):
        if entry.is_symlink():
            raise ValueError("Symlink in inventory")
        if entry.name.startswith("."):
            continue
        paths = sorted(entry.glob("*.php")) if entry.is_dir() else [entry]
        for path in paths:
            if path.suffix != ".php" or not path.is_file() or path.name.startswith("."):
                continue
            data = headers(path)
            if not data.get("Plugin Name"):
                continue
            slug = entry.name if entry.is_dir() else entry.stem
            relative = path.relative_to(root).as_posix()
            if slug in result or not data.get("Version"):
                raise ValueError("Ambiguous plugin inventory")
            result[slug] = {
                "name": slug,
                "version": data["Version"],
                "status": "active" if relative in active else "inactive",
            }
            seen.add(relative)
    if active - seen:
        raise ValueError("Missing active plugin files")
    return result


def versions(site, theme):
    style = site / "wp-content/themes" / theme / "style.css"
    version = site / "wp-includes/version.php"
    if style.parent.is_symlink() or version.is_symlink():
        raise ValueError("Symlink in inventory")
    match = re.search(
        r"""(?m)^\s*\$wp_version\s*=\s*['"]([^'"]+)['"]""",
        version.read_text(encoding="utf-8"),
    )
    if not match:
        raise ValueError("WordPress version unavailable")
    return match[1], headers(style)["Version"]
