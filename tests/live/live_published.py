"""Run the published incident through the real selector on a dedicated demo copy.
Only the installation and settings are specified here. No recorded outcomes.
Run from the private agent's app with PYTHONPATH=. and a free disposable lab.
"""

import copy
import datetime as dt
import io
import json
import secrets
import subprocess
import time
import zipfile
from pathlib import Path

from replay_extensions import PACKAGES

from agent.casebook import archive, exclusive, write
from agent.detective import investigate
from agent.engine import LAB, ROOT, load, remote, trial
from agent.gateway import Box, sha
from agent.planner import Planner
from agent.snapshots import read_pair


class Research(Box):
    def folder(self, *names):
        return super().folder("Published", *names)


def setup(reference, packages):
    load(reference, reference, [], "checkout", None)
    active = json.loads(
        remote(
            "wp",
            "--path=" + ROOT + "/site",
            "--skip-plugins",
            "--skip-themes",
            "option",
            "get",
            "active_plugins",
            "--format=json",
        )
    )
    current = copy.deepcopy(reference)
    current.name = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ-published")
    current.folder = current.digest = None
    for package, checksum in PACKAGES.items():
        content = (packages / package).read_bytes()
        if sha(content) != checksum:
            raise ValueError("Unreviewed archive")
        slug, version = package.removesuffix(".zip").split(".", 1)
        if slug in current.m["plugins"]:
            raise ValueError("Use a reference without the additional plugins")
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for entry in z.infolist():
                if not entry.is_dir():
                    if not entry.filename.startswith(
                        slug + "/"
                    ) or ".." in entry.filename.split("/"):
                        raise ValueError("Bad path")
                    current.members["wp-content/plugins/" + entry.filename] = z.read(
                        entry
                    )
        current.m["plugins"][slug] = version
        current.m["active"].append(slug)
        active.append(f"{slug}/{slug}.php")
    # Same integration option as in the published setup. Constant for every trial.
    for option, value in {
        "active_plugins": sorted(active),
        "mc4wp_integrations": {"woocommerce": {"enabled": 1}},
    }.items():
        encoded = remote(
            "php",
            "-n",
            "-r",
            "echo bin2hex(serialize(json_decode($argv[1],true)));",
            json.dumps(value),
        )
        current.db += (
            "\nINSERT INTO wp_options(option_name,option_value,autoload) VALUES ('"
            + option
            + "', UNHEX('"
            + bytes.fromhex(encoded).hex()
            + "'),'yes') ON DUPLICATE KEY UPDATE option_value=VALUES(option_value);\n"
        ).encode()
    return current


def run():
    good, latest = read_pair(Box())
    if good is not latest or good is None:
        raise ValueError("Requires a qualified current demonstration backup")
    current = setup(good, Path(__file__).parent / "packages")
    start = dt.datetime.now(dt.UTC)
    token = start.strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(2)
    folder = Path("published") / token
    folder.mkdir(parents=True)
    case = {
        "source": "owner",
        "id": token,
        "started": start.isoformat(),
        "opened": True,
        "complaint": "Guest checkout is blocked",
        "runs": [],
        "published_reproduction": True,
        "archives": PACKAGES,
        "database_copy": sha(current.db),
    }

    def save():
        write(folder / "report.json", case)

    def play(s, g, swap, kind, n, baseline):
        print("Engine selected", n, swap, flush=True)
        return trial(s, g, swap, kind, folder / str(n), baseline)

    clock = time.monotonic()
    print("Investigating", token, flush=True)
    investigate(case, good, current, Planner(), set(), play, save)
    case["elapsed_s"] = round(time.monotonic() - clock, 2)
    case["finished"] = dt.datetime.now(dt.UTC).isoformat()
    save()
    print("Observed", case["verdict"], case["detail"], flush=True)
    box = Research()
    archive(box, case, folder, save)
    item = next(x for x in box.items(case["box"]) if x["name"] == "report.json")
    if json.loads(box.get(item["id"])) != case:
        raise RuntimeError("Box report mismatch")
    print("Archived", token, len(case["evidence"]), case["model"], flush=True)


if __name__ == "__main__":
    with exclusive():
        try:
            run()
        finally:
            remote("/bin/true")
            subprocess.run(
                ["sprite-env", "sprite", "restore", LAB, "v1"], check=True, timeout=110
            )
            print("Restored disposable lab", flush=True)
