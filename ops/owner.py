"""Run locally under the store owner's existing Fly login. No secrets in the plan."""

import argparse
import json
import re
import subprocess
import sys

DEMO_ORG = "kittu-trades"


def invoke(options, role, args):
    if options.org != DEMO_ORG:
        raise ValueError(
            "Owner controls are reserved for the authorized demo organization"
        )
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
        cmd,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        timeout=1250,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout.strip()


def operator(a, action, value=""):
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{4}", a.case) or not re.fullmatch(
        "[a-zA-Z0-9_-]*", value
    ):
        raise ValueError("Unexpected case, digest or slug")
    script = 'cd ~/whodunit/app && python3 -m store.repair "$@"'
    args = ["bash", "-lc", script, "owner", action, a.case]
    if value:
        args.append(value)
    output = invoke(a, "store", args)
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


def main(a, progress=lambda _: None):
    if a.action == "recover":
        progress("Checking interrupted repair")
        current = operator(a, "status")
        if (
            current["phase"] not in ("switching", "awaiting check", "recovering")
            or current.get("approval") != a.value
        ):
            raise ValueError("Recovery requires the exact interrupted approval")
        result = operator(a, "recover", a.value)
        sync(a)
        if result["phase"] == "original files restored":
            return check_restored(a, progress)
        return result
    if a.action != "approve":
        record = operator(a, a.action, a.value)
        sync(a)
        return record
    if not re.fullmatch("[a-f0-9]{64}", a.value):
        raise ValueError("Pass the exact reviewed plan digest")
    progress("Checking store and swapping approved files")
    state = operator(a, "approve", a.value)
    try:
        if state["phase"] != "awaiting check":
            raise RuntimeError("Inspect store journal")
        progress("Checking out on a fresh copy")
        post = followup(a)
        print("Post-check", post, flush=True)
        progress("Comparing database, plugin and receipt")
        final = operator(a, "verify", post)
    except (
        subprocess.SubprocessError,
        ValueError,
        RuntimeError,
        OSError,
        StopIteration,
        KeyboardInterrupt,
    ):
        if getattr(a, "supervised", False):
            raise
        # A dropped connection can mean the exchange already happened. Resolve by journal.
        state = operator(a, "status")
        if (
            state["phase"] in ("switching", "awaiting check", "recovering")
            and not state.get("verification_error")
            and state.get("approval") == a.value
        ):
            recovered = operator(a, "recover", a.value)
            if (
                isinstance(recovered, dict)
                and recovered.get("phase") == "original files restored"
                and "plan" in recovered
            ):
                sync(a)
                return check_restored(a, progress)
        raise
    sync(a)
    if final["phase"] == "original files restored":
        return check_restored(a, progress)
    return final


def check_restored(a, progress):
    progress("Testing checkout again after restoring original files")
    check = followup(a)
    result = operator(a, "record-recovery", check)
    sync(a)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument(
        "action", choices=["prepare", "status", "approve", "reject", "recover"]
    )
    p.add_argument("case")
    p.add_argument("value", nargs="?", default="")
    args = p.parse_args()
    result = main(args)
    if args.action == "approve" and result["phase"] != "verified":
        sys.exit("Repair unverified. Inspect the recovery result.")
