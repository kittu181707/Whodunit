"""Two tightly scoped native grants. There is no general shell tool for the planner."""

import base64
import json
import subprocess
import time
from pathlib import Path

from gateway import Box, sha
from snapshots import bundle, read_pair

LAB = "whodunit-lab"
ROOT = "/home/sprite/whodunit"
RUN = ROOT + "/trial"
PY = ROOT + "/.venv/bin/python"
HOME = Path(__file__).resolve().parent.parent / "cases"
APPEND = """import sys,base64
with open('/home/sprite/whodunit/input.zip',sys.argv[1]) as f:
    f.write(base64.b64decode(''.join(sys.argv[2:]),validate=True))
"""
EXPAND = """import sys,hashlib,zipfile,pathlib
p=pathlib.Path('/home/sprite/whodunit/input.zip')
assert hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[1]
zipfile.ZipFile(p).extractall(p.parent/'trial')
"""


def remote(*args):
    p = subprocess.run(
        [
            "sprite-env",
            "sprite",
            "exec",
            LAB,
            "--no-stream",
            "--timeout-ms",
            "90000",
            "--max-output-bytes",
            "1048576",
            "--",
            *args,
        ],
        capture_output=True,
        check=False,
        timeout=115,
    )
    if p.returncode:
        raise RuntimeError("Lab bridge rejected command")
    r = json.loads(p.stdout)
    if r["name"] != LAB or r.get("truncated") or r["exit_status"]:
        raise RuntimeError("Lab command failed: " + args[0])
    return r["stdout"]


def load(data):
    if len(data) > 36_000_000:
        raise ValueError("Bundle too large for the time budget")
    start = time.monotonic()
    # Wake a suspended lab before requesting a destructive checkpoint restore.
    remote("/bin/true")
    for attempt in range(3):
        result = subprocess.run(
            ["sprite-env", "sprite", "restore", LAB, "v1"],
            check=False,
            capture_output=True,
            timeout=110,
        )
        if result.returncode == 0:
            break
        if attempt == 2:
            raise RuntimeError("Checkpoint restore unavailable")
        time.sleep(5 * (attempt + 1))
    restored = round(time.monotonic() - start, 2)
    print("v1 restored", restored, "seconds, sending", len(data), "bytes", flush=True)
    for n in range(0, len(data), 57000):
        b = base64.b64encode(data[n : n + 57000]).decode()
        remote(
            PY,
            "-c",
            APPEND,
            "ab" if n else "wb",
            *[b[k : k + 4000] for k in range(0, len(b), 4000)],
        )
    remote(PY, "-c", EXPAND, sha(data))
    if remote(PY, RUN + "/load.py").strip() != "ready":
        raise RuntimeError("Lab did not acknowledge configuration")
    return restored


def verify(output):
    r = json.loads(remote(PY, RUN + "/verify.py"))
    allowed = {
        "Add to cart",
        "Apply SAVE10",
        "Check total",
        "Guest details",
        "Place order",
    }
    if (
        r.get("outcome") not in ("pass", "fail", "error")
        or r.get("step") not in allowed
        or not set(r["steps"]) <= allowed
    ):
        raise ValueError("Unknown checkout response")
    if r["outcome"] == "pass" and (
        set(r["steps"]) != allowed or r.get("total") != "$10.80"
    ):
        raise ValueError("Incomplete checkout response")
    output.mkdir(parents=True, exist_ok=True)
    for name in ("checkout.png", "checkout.webm", "php.log"):
        path = RUN + "/" + name
        size = int(remote("/usr/bin/stat", "-c", "%s", path))
        if not 0 <= size < 15_000_000:
            raise ValueError("Evidence exceeds limit")
        with (output / name).open("wb") as f:
            for n in range(0, size, 66000):
                chunk = remote(
                    PY,
                    "-c",
                    "import base64,sys;f=open(sys.argv[1],'rb');f.seek(int(sys.argv[2]));print(base64.b64encode(f.read(66000)).decode())",
                    path,
                    str(n),
                )
                f.write(base64.b64decode(chunk.strip(), validate=True))
        if (output / name).stat().st_size != size:
            raise ValueError("Incomplete evidence")
    return {k: r[k] for k in ("steps", "outcome", "step", "total") if k in r}


def trial(snapshot, good, swap, kind, output):
    start = time.monotonic()
    restored = load(bundle(snapshot, good, swap, kind))
    result = verify(output)
    result.update(restore_s=restored, seconds=round(time.monotonic() - start, 2))
    print(snapshot.name, swap, result, flush=True)
    return result


if __name__ == "__main__":
    good, current = read_pair(Box())
    for s in (good, current):
        for i in range(2):
            r = trial(s, good, [], "checkout", HOME / "preflight" / s.name / str(i + 1))
            if s is good and r["outcome"] != "pass":
                raise SystemExit("Could not reproduce. Check the control.")
