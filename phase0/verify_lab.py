"""Run on whodunit-agent after applying the lab's network policy externally."""

import base64
import json
import subprocess
import time
from pathlib import Path

LAB = "whodunit-lab"
ROOT = "/home/sprite/whodunit"


def lab_exec(*argv, expected=0):
    result = subprocess.run(
        [
            "sprite-env",
            "sprite",
            "exec",
            LAB,
            "--no-stream",
            "--timeout-ms",
            "60000",
            "--max-output-bytes",
            "1048576",
            "--",
            *argv,
        ],
        check=True,
        stdout=subprocess.PIPE,
        timeout=100,
    )
    reply = json.loads(result.stdout)
    if (
        reply["name"] != LAB
        or reply.get("truncated")
        or reply["exit_status"] != expected
    ):
        raise RuntimeError(
            f"{argv[0]} failed the lab check, status {reply['exit_status']}"
        )
    return reply


def main():
    output = (
        Path.home()
        / "whodunit"
        / "evidence"
        / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    )
    denied = lab_exec(
        "curl",
        "--max-time",
        "8",
        "-sS",
        "-o",
        "/dev/null",
        "https://example.com/",
        expected=6,
    )
    print("Lab curl exit 6. Verify policy_denied in Fly's separate egress audit.")
    result = lab_exec(f"{ROOT}/.venv/bin/python", f"{ROOT}/checkout.py", "--screenshot")
    logs, sep, image = result["stdout"].partition("SCREENSHOT ")
    if not sep:
        raise RuntimeError("Missing lab checkout screenshot")
    capture = base64.b64decode(image.strip(), validate=True)
    if not capture.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Invalid PNG")
    report = {
        "curl_exit": denied["exit_status"],
        "checkout": json.loads(logs.strip().splitlines()[-1]),
    }
    if report["checkout"]["status"] != 200:
        raise RuntimeError("Unexpected checkout status")
    output.mkdir(parents=True, mode=0o700)
    (output / "checkout.png").write_bytes(capture)
    (output / "checks.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    print("Evidence on agent:", output)


if __name__ == "__main__":
    main()
