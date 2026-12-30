"""Optional synthetic regression on a real isolated WooCommerce restore. No store writes."""

import copy
import json
import secrets
import subprocess
import time
from pathlib import Path

from casebook import exclusive
from detective import investigate
from engine import LAB, ROOT, load, remote, trial
from gateway import Box
from planner import Planner
from snapshots import read_pair


def perturb(original, count):
    # Obtain WordPress's own encoding of the installed entrypoints from a lab restore.
    load(original, original, [], "checkout", None)
    installed = json.loads(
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
    changed = copy.copy(original)
    changed.m = copy.deepcopy(original.m)
    changed.members = dict(original.members)
    changed.name = "synthetic-" + secrets.token_hex(4)
    changed.folder = None
    changed.digest = None
    generated = []
    for i in range(count):
        slug = "sample-" + secrets.token_hex(4)
        generated.append(slug)
        path = slug + "/main.php"
        installed.append(path)
        changed.m["active"].append(slug)
        changed.m["plugins"][slug] = "1.0"
        # Trigger a checkout discrepancy only when the entire synthetic group is present.
        condition = " && ".join(
            "in_array('" + item + "/main.php',get_option('active_plugins'),true)"
            for item in generated
        )
        body = "<?php\n/* Plugin Name: " + slug + "\nVersion: 1.0\n*/\n"
        if i == count - 1:
            body += (
                "if ("
                + condition
                + ") { add_filter('woocommerce_coupon_is_valid', '__return_false'); }\n"
            )
        changed.members["wp-content/plugins/" + path] = body.encode()
    encoded = remote(
        "php",
        "-n",
        "-r",
        "echo bin2hex(serialize(json_decode($argv[1],true)));",
        json.dumps(installed),
    )
    changed.db += (
        b"\nUPDATE wp_options SET option_value=UNHEX('"
        + bytes.fromhex(encoded).hex().encode()
        + b"') WHERE option_name='active_plugins';\n"
    )
    return changed, generated


def main(count):
    if LAB != "whodunit-lab" or count not in (1, 2) or not __debug__:
        raise SystemExit(
            "Requires disposable lab, one or two synthetic plugins and assertions"
        )
    with exclusive():
        try:
            start = time.monotonic()
            _, original = read_pair(Box())
            retrieval = round(time.monotonic() - start, 2)
            current, expected = perturb(original, count)
            folder = Path("synthetic") / current.name
            folder.mkdir(parents=True)
            case = {
                "source": "nightly",
                "runs": [],
                "opened": False,
                "synthetic": True,
                "retrieval_s": retrieval,
            }

            def save():
                (folder / "report.json").write_text(json.dumps(case, indent=2))

            def play(s, g, swap, kind, n, baseline):
                assert s is current
                return trial(s, g, swap, kind, folder / str(n), baseline)

            investigate(case, original, current, Planner(), set(), play, save)
            case["elapsed_s"] = round(time.monotonic() - start, 2)
            save()
            print("Synthetic lab", current.name, case["verdict"], case["detail"])
            print(
                "Retrieval",
                retrieval,
                "total",
                case["elapsed_s"],
                "runs",
                len(case["runs"]),
            )
            assert case["verdict"] == "solved"
            assert {c["slug"] for c in case["cards"] if c["status"] == "guilty"} == set(
                expected
            )
        finally:
            subprocess.run(
                ["sprite-env", "sprite", "restore", LAB, "v1"],
                check=True,
                capture_output=True,
            )
            print("Lab reset")


if __name__ == "__main__":
    import sys

    main(int(sys.argv[1]))
