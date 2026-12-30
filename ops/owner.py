"""Run locally under the store owner's existing Fly login. No secrets in the plan."""

import argparse
import json
import re
import subprocess
import sys


def invoke(options, role, args):
    cmd = [
        options.fly,
        "sprites",
        "exec",
        "-o",
        options.org,
        "-s",
        "whodunit-" + role,
        "--timeout",
        "20m",
        "--no-port-forward",
        "--",
        *args,
    ]
    return subprocess.run(
        cmd, check=True, text=True, stdout=subprocess.PIPE, timeout=1250
    ).stdout.strip()


def operator(a, action, value=""):
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{4}", a.case) or not re.fullmatch(
        "[a-zA-Z0-9_-]*", value
    ):
        raise ValueError("Unexpected case, digest or slug")
    script = 'cd ~/whodunit/app && python3 -m store.repair "$@"'
    output = invoke(a, "store", ["bash", "-lc", script, "owner", action, a.case, value])
    print(output, flush=True)
    return json.loads(
        next(line for line in output.splitlines() if line.startswith('{"phase":'))
    )


def followup(a):
    code = """import os,sys,json
os.chdir('/home/sprite/whodunit/app')
sys.path.insert(0,os.getcwd())
from casebook import execute
c=execute("Back up and check now",fresh=True)
print("POSTCHECK",c["id"])
"""
    output = invoke(a, "agent", ["/home/sprite/whodunit/.venv/bin/python", "-c", code])
    return next(l.split()[1] for l in output.splitlines() if l.startswith("POSTCHECK "))


def sync(a):
    print(
        invoke(
            a,
            "agent",
            [
                "/home/sprite/whodunit/.venv/bin/python",
                "/home/sprite/whodunit/app/receipts.py",
                a.case,
            ],
        )
    )


def main(a):
    if a.action != "approve":
        operator(a, a.action, a.value)
        sync(a)
        return
    if not re.fullmatch("[a-f0-9]{64}", a.value):
        raise ValueError("Pass the exact reviewed plan digest")
    try:
        state = operator(a, "approve", a.value)
        if state["phase"] != "awaiting check":
            raise RuntimeError("Inspect store journal")
        post = followup(a)
        print("Post-check", post, flush=True)
        final = operator(a, "verify", post)
    except (
        subprocess.SubprocessError,
        ValueError,
        RuntimeError,
        OSError,
        StopIteration,
        KeyboardInterrupt,
    ):
        # A dropped connection can mean the exchange already happened. Resolve by journal.
        state = operator(a, "status")
        if (
            state["phase"] in ("switching", "awaiting check", "recovering")
            and state.get("approval") == a.value
        ):
            operator(a, "recover")
        raise
    sync(a)
    if final["phase"] != "verified":
        sys.exit("Repair unverified. Check the journal and original business failure.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument(
        "action", choices=["prepare", "status", "approve", "reject", "recover"]
    )
    p.add_argument("case")
    p.add_argument("value", nargs="?", default="")
    main(p.parse_args())
