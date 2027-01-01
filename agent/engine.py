"""Two tightly scoped native grants. There is no general shell tool for the planner."""

import base64
import json
import subprocess
import time
from pathlib import Path

from agent.gateway import Box, sha
from agent.snapshots import bundle, diff, read_pair
from lab.measure import NO_PRODUCT, checked_choice, checked_totals, stages

LAB = "whodunit-lab"
ROOT = "/home/sprite/whodunit"
RUN = ROOT + "/trial"
PY = ROOT + "/.venv/bin/python"
HOME = Path(__file__).resolve().parents[2] / "cases"
APPEND = """import sys,base64
with open('/home/sprite/whodunit/input.zip',sys.argv[1]) as f:
    f.write(base64.b64decode(''.join(sys.argv[2:]),validate=True))
"""
EXPAND = """import sys,hashlib,zipfile,pathlib
p=pathlib.Path('/home/sprite/whodunit/input.zip')
assert hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[1]
zipfile.ZipFile(p).extractall(p.parent/'trial')
"""


class TooLarge(ValueError):
    """The shop's software does not fit the lab. The message is shown to the owner."""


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


def reset():
    """Return the lab to its clean checkpoint. Nothing a shop sent survives this."""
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
            return
        if attempt < 2:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("Checkpoint restore unavailable")


def load(snapshot, good, swap, kind, baseline, wanted=None):
    start = time.monotonic()
    reset()
    restored = round(time.monotonic() - start, 2)
    inventory = json.loads(
        remote(PY, "-c", (Path(__file__).parents[1] / "lab/trees.py").read_text())
    )
    data = bundle(snapshot, good, swap, kind, baseline, inventory, wanted)
    if len(data) > 36_000_000:
        raise TooLarge(
            "The active plugins and theme are too large for the lab. No checkout ran."
        )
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
    ready, *versions = remote(PY, RUN + "/load.py").split()
    if ready != "ready" or len(versions) != 2:
        raise RuntimeError("Lab did not acknowledge configuration")
    return restored, dict(zip(("wordpress", "php"), versions, strict=True))


def validate_result(r, baseline):
    """Reject malformed or inconsistent replies without turning errors into plugin failures."""
    if (
        r.get("outcome") == "unavailable"
        and baseline is None
        and r.get("step") == "Select product"
        and r.get("steps") == []
    ):
        return {"outcome": "unavailable", "step": "Select product", "steps": []}
    if r.get("outcome") == "explained" and baseline is None:
        reason = r.get("reason")
        if (
            r.get("step") != "Select product"
            or r.get("steps") != []
            or not isinstance(reason, str)
            or not 0 < len(reason.strip()) <= 400
            or type(r.get("conclusive")) is not bool
        ):
            raise ValueError("Unknown explanation")
        return {
            "outcome": "explained",
            "step": "Select product",
            "steps": [],
            "reason": " ".join(reason.split()),
            "conclusive": r["conclusive"],
        }
    named = r.get("named")
    if named is not None and (
        not isinstance(named, dict)
        or set(named) != {"coupon", "product"}
        or not all(type(v) is bool for v in named.values())
    ):
        raise ValueError("Unknown catalog reply")
    selection = checked_choice(r.get("selection"))
    if baseline and selection != baseline["selection"]:
        raise ValueError("The lab changed the selected cart")
    allowed = stages(selection)
    steps = r.get("steps")
    if (
        r.get("outcome") not in ("pass", "fail", "error")
        or not isinstance(steps, list)
        or steps != allowed[: len(steps)]
        or r.get("step") not in allowed
    ):
        raise ValueError("Unknown checkout response")
    if r["outcome"] == "pass":
        values = checked_totals(selection, r.get("totals"))
        if (
            steps != allowed
            or r["step"] != allowed[-1]
            or r.get("total") != values["total"]
        ):
            raise ValueError("Incomplete checkout response")
        if baseline and "totals" in baseline and values != baseline["totals"]:
            raise ValueError("Inconsistent verifier response")
    elif len(steps) >= len(allowed) or r["step"] != allowed[len(steps)]:
        raise ValueError("Unexpected failure step")
    return {
        k: r[k]
        for k in ("steps", "outcome", "step", "total", "totals", "selection", "named")
        if k in r
    }


def verify(output, baseline):
    r = validate_result(json.loads(remote(PY, RUN + "/verify.py")), baseline)
    if r["outcome"] in ("unavailable", "explained"):
        return r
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
    return r


def trial(snapshot, good, swap, kind, output, baseline=None, wanted=None):
    start = time.monotonic()
    restored, lab = load(snapshot, good, swap, kind, baseline, wanted)
    result = verify(output, baseline)
    result.update(
        lab=lab, restore_s=restored, seconds=round(time.monotonic() - start, 2)
    )
    print(
        snapshot.name,
        swap,
        result["outcome"],
        result.get("totals"),
        "restore",
        restored,
        flush=True,
    )
    return result


if __name__ == "__main__":
    good, current = read_pair(Box())
    if good is None:
        raise SystemExit(
            "Run python -m agent.casebook --nightly to check the first backup."
        )
    expected = None
    for label, swap in (
        ("control", [c["slug"] for c in diff(good, current)]),
        ("latest", []),
    ):
        for i in range(2):
            result = trial(
                current,
                good,
                swap,
                "checkout",
                HOME / "preflight" / current.name / label / str(i + 1),
                expected,
            )
            if result["outcome"] == "unavailable":
                raise SystemExit(NO_PRODUCT)
            if label == "control":
                if result["outcome"] != "pass":
                    raise SystemExit("Could not reproduce. Check the control.")
                expected = {
                    "selection": result["selection"],
                    "totals": result["totals"],
                }
