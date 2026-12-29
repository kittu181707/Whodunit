"""Run the first Whodunit risk checks from a workstation with a Fly login."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

AGENT = "whodunit-agent"
PROBE = Path(__file__).with_name("probe.py")


class Blocked(Exception):
    pass


def check_version(output):
    match = re.search(r"\bv(\d+)\.(\d+)\.(\d+)\b", output)
    if not match or tuple(map(int, match.groups())) < (0, 5, 34):
        raise Blocked("Use flyctl v0.5.34 or later for Sprites 2.")


def should_create(inventory, create):
    """Count all Sprites. Never treat an incomplete list as an empty org."""
    if not isinstance(inventory, dict) or inventory.get("has_more"):
        raise Blocked("Incomplete Sprite inventory.")
    sprites = inventory.get("sprites")
    if not isinstance(sprites, list) or any(
        not isinstance(row, dict)
        or not isinstance(row.get("name"), str)
        or not row["name"]
        for row in sprites
    ):
        raise Blocked("Could not read Sprite names.")
    print(f"Organization has {len(sprites)} Sprite(s), including sleeping ones.")
    if any(s["name"] == AGENT for s in sprites):
        return False
    if len(sprites) >= 3:
        raise Blocked("Three Sprite slots already occupied. No Sprite created.")
    if not create:
        raise Blocked(f"{AGENT} is absent. Use --create to provision it.")
    return True


def run(fly, *args, stdin=None):
    print("+", fly, *args, flush=True)
    result = subprocess.run(
        [fly, *args],
        check=False,
        input=stdin,
        capture_output=True,
        env={**os.environ, "FLY_NO_PROMPT": "1"},
        timeout=300,
    )
    output = result.stdout.decode("utf-8", "replace")
    if result.returncode:
        if stdin is not None:
            # The probe prints only its sanitized progress and verdict.
            print(output, end="")
        error = result.stderr.decode("utf-8", "replace")
        if "status 402" in error:
            raise Blocked(
                "Fly returned HTTP 402. Check the organization's billing in Fly."
            )
        if "Sprites 1" in error:
            raise Blocked(
                "Fly reported Sprites 1. Review the organization's Sprites settings."
            )
        if "401" in error or "not logged in" in error.lower():
            raise Blocked("Check your local Fly login.")
        raise Blocked(f"Command exited with status {result.returncode}.")
    return output


def execute(args):
    version = run(args.fly, "version")
    print(version.strip(), flush=True)
    check_version(version)
    org = ("-o", args.org)
    inventory = json.loads(run(args.fly, "sprites", "list", *org, "--json"))
    if should_create(inventory, args.create):
        # --no-start requires Sprites 2. The first exec wakes the new Sprite.
        created = json.loads(
            run(
                args.fly,
                "sprites",
                "create",
                *org,
                AGENT,
                "--no-start",
                "--skip-console",
                "--json",
            )
        )
        if not isinstance(created, dict) or created.get("name") != AGENT:
            raise Blocked(
                "Could not confirm creation. Check the inventory before retrying."
            )
        print(f"Created {AGENT}.")
    else:
        print(f"Reusing {AGENT}.")
    upload_args = [] if args.box_folder is None else ["--box-folder", args.box_folder]
    print(
        run(
            args.fly,
            "sprites",
            "exec",
            *org,
            "-s",
            AGENT,
            "--no-port-forward",
            "--stdin",
            "--",
            "python3",
            "-",
            *upload_args,
            stdin=PROBE.read_bytes(),
        ),
        end="",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fly", default="flyctl", help="Path to flyctl v0.5.34+")
    parser.add_argument("--org", required=True, help="Fly organization slug")
    parser.add_argument(
        "--create", action="store_true", help=f"Create {AGENT} if absent"
    )
    parser.add_argument("--box-folder", help="Run step 2 in this numeric Box folder ID")
    args = parser.parse_args()
    if args.box_folder is not None and not re.fullmatch("[0-9]+", args.box_folder):
        parser.error("--box-folder must be a numeric Box folder ID")
    try:
        execute(args)
    except (Blocked, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"Stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
