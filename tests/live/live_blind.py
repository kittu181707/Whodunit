"""On the private agent, use only a disposable lab and a read-only Box snapshot."""

import copy
import json
import secrets
import subprocess
import time
from pathlib import Path

from agent.casebook import exclusive, write
from agent.detective import investigate
from agent.engine import LAB, ROOT, load, remote, trial
from agent.gateway import Box, sha
from agent.planner import Planner
from agent.snapshots import read_pair


def prepare(snapshot, size, faults):
    load(snapshot, snapshot, [], "checkout", None)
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
    current = copy.deepcopy(snapshot)
    current.name = "blind-" + secrets.token_hex(6)
    current.folder = current.digest = None
    slugs = sorted("change-" + secrets.token_hex(6) for _ in range(size))
    selected = secrets.SystemRandom().sample(slugs, faults)
    key = {"nonce": secrets.token_hex(16), "faults": sorted(selected)}
    for slug in slugs:
        path = slug + "/main.php"
        active.append(path)
        current.m["active"].append(slug)
        current.m["plugins"][slug] = "1.0"
        body = "<?php\n/* Plugin Name: " + slug + "\nVersion: 1.0\n*/\n"
        if slug in selected:
            amount = secrets.randbelow(20) + 1
            body += (
                "add_action('woocommerce_cart_calculate_fees', static function($cart){$cart->add_fee('"
                + slug
                + "',"
                + str(amount)
                + ");});\n"
            )
        current.members["wp-content/plugins/" + path] = body.encode()
    encoded = remote(
        "php",
        "-n",
        "-r",
        "echo bin2hex(serialize(json_decode($argv[1],true)));",
        json.dumps(active),
    )
    current.db += (
        b"\nUPDATE wp_options SET option_value=UNHEX('"
        + bytes.fromhex(encoded).hex().encode()
        + b"') WHERE option_name='active_plugins';\n"
    )
    return current, key


def commitment(key):
    return sha(json.dumps(key, sort_keys=True).encode())


def run(original, mode):
    independent = mode == "independent"
    content = mode == "content"
    current, key = prepare(
        original, 2 if independent or content else 6, 2 if independent else 1
    )
    if content:
        # Two revisions of each generated plugin have identical headers.
        # No fault identity is given to the selector or the model.
        previous = copy.deepcopy(current)
        previous.name = "earlier-" + secrets.token_hex(5)
        # The generated earlier build has no independent Box qualification.
        previous.verified_by = None
        for slug in set(current.m["plugins"]) - set(original.m["plugins"]):
            path = f"wp-content/plugins/{slug}/main.php"
            previous.members[path] = (
                current.members[path].split(b"*/", 1)[0] + b"*/\n// previous build\n"
            )
        original = previous
    folder = Path("synthetic") / current.name
    folder.mkdir(parents=True)
    case = {
        "source": "nightly",
        "synthetic": True,
        "opened": False,
        "runs": [],
        "commitment": commitment(key),
    }
    start = time.monotonic()
    print(mode, current.name, "sealed", case["commitment"], flush=True)

    def play(s, g, swap, kind, n, baseline):
        return trial(s, g, swap, kind, folder / str(n), baseline)

    def save():
        write(folder / "report.json", case)

    save()
    investigate(case, original, current, Planner(), set(), play, save)
    case["elapsed_s"] = round(time.monotonic() - start, 2)
    result = sorted(c["slug"] for c in case["cards"] if c["status"] == "guilty")
    print("Diagnosis", case["verdict"], result, len(case["runs"]), flush=True)
    save()
    assert commitment(key) == case["commitment"]
    case["reveal"] = key
    save()
    print("Reveal", key, "elapsed", case["elapsed_s"], flush=True)
    runs = case["runs"]
    assert len(runs) <= 12
    assert [r["outcome"] for r in runs[:4]] == ["pass", "pass", "fail", "fail"]
    if independent:
        assert len(runs) == 8 and not result and case["verdict"] == "inconclusive"
        for slug in key["faults"]:
            trials = [r for r in runs if r["reverted"] == [slug]]
            assert len(trials) == 2 and all(r["outcome"] == "fail" for r in trials)
    else:
        if content:
            assert len(case["cards"]) == 2
            assert all(
                c["change"] == "content"
                and c["old"] == c["new"]
                and c["migration"] is None
                for c in case["cards"]
            )
        else:
            assert any(r["config"].startswith("Undo group") for r in runs)
        assert result == key["faults"] and case["verdict"] == "solved"
        assert (
            len([r for r in runs if r["reverted"] == result and r["outcome"] == "pass"])
            == 2
        )
    print("Confirmed", mode, flush=True)


if __name__ == "__main__":
    import sys

    modes = sys.argv[1:]
    if (
        not __debug__
        or LAB != "whodunit-lab"
        or not modes
        or set(modes) - {"blind", "independent", "content"}
    ):
        raise SystemExit("Choose blind, content or independent on the disposable lab")
    with exclusive():
        _, original = read_pair(Box())
        try:
            for mode in modes:
                run(original, mode)
        finally:
            remote("/bin/true")
            subprocess.run(
                ["sprite-env", "sprite", "restore", LAB, "v1"],
                capture_output=True,
                check=True,
            )
            print("Restored v1", flush=True)
