"""Explicitly opt-in, isolated checkout replay of a published WooCommerce report.

Use outside scheduled patrols. The operator exclusively reserves the private disposable
lab for this run. No access to a paired store, Box, or an account on a plugin service.
"""

import argparse
import hashlib
import io
import json
import subprocess
import tarfile
import time
from pathlib import Path

PACKAGES = {
    "mailchimp-for-wp.4.14.0.zip": "11bc5ebea2edbe9ab1ca9e41c112bea77c4636a58f5790a39a3fba66bd0b468c",
    "faz-cookie-manager.1.27.0.zip": "f528cc307dbcd22064eebfa59304e65de2c3991d7c670820b44cb99e7db49ae9",
}
ROOT = Path(__file__).resolve().parents[2]
SETUP = """set -eu
cd ~/whodunit/site
test "$(wp option get home)" = http://127.0.0.1:8080
wp option update mc4wp_integrations '{"woocommerce":{"enabled":1}}' --format=json
wp eval 'echo "WooCommerce ".WC_VERSION."\\n";'
for p in "$@"; do
 wp plugin install "../replay/$p" --activate
done
wp option update mc4wp_integrations '{"woocommerce":{"enabled":1}}' --format=json
cd ../replay
touch started
../.venv/bin/python verify.py
"""


def run(a):
    lab = "whodunit-lab"

    def call(cmd, data=None):
        return subprocess.run(
            [a.fly, "sprites", cmd[0], "-o", a.org, "-s", lab, *cmd[1:]],
            input=data,
            check=True,
            capture_output=True,
            timeout=180,
        ).stdout.decode()

    def reset():
        call(["exec", "--no-port-forward", "--timeout", "45s", "--", "/bin/true"])
        call(["restore", "--yes", "v1"])
        print("v1 ready", flush=True)

    versions = list(PACKAGES)
    for name, checksum in PACKAGES.items():
        if hashlib.sha256((a.packages / name).read_bytes()).hexdigest() != checksum:
            raise ValueError("Package does not match pinned archive")
    a.out.mkdir(parents=True, exist_ok=False)
    baseline = None
    trials = []
    try:
        for i, group in enumerate([[], versions, versions[:1], versions[1:]]):
            for n in [1, 2]:
                start = time.monotonic()
                reset()
                buf = io.BytesIO()
                with tarfile.open(mode="w:gz", fileobj=buf) as arc:
                    for name in group:
                        arc.add(a.packages / name, arcname=name)
                    for name in ["verify.py", "measure.py", "catalog.php"]:
                        arc.add(ROOT / "lab" / name, arcname=name)
                    config = json.dumps({"baseline": baseline}).encode()
                    entry = tarfile.TarInfo("config.json")
                    entry.size = len(config)
                    arc.addfile(entry, io.BytesIO(config))
                script = (
                    "mkdir -p ~/whodunit/replay && tar -xzf - -C ~/whodunit/replay && "
                    + SETUP
                )
                output = call(
                    [
                        "exec",
                        "--stdin",
                        "--no-port-forward",
                        "--",
                        "bash",
                        "-lc",
                        script,
                        "setup",
                        *group,
                    ],
                    buf.getvalue(),
                )
                result = json.loads(output.strip().splitlines()[-1])
                print(
                    i,
                    n,
                    group,
                    result["outcome"],
                    result.get("step"),
                    round(time.monotonic() - start, 2),
                    flush=True,
                )
                trials.append({"group": group, "attempt": n, "result": result})
                (a.out / "report.json").write_text(json.dumps(trials, indent=2))
                if i == 0:
                    if result["outcome"] != "pass":
                        raise RuntimeError("Control failed")
                    baseline = {k: result[k] for k in ("selection", "totals")}
                if (
                    i == 1
                    and result["outcome"] == "pass"
                    and n == 2
                    and trials[-2]["result"]["outcome"] == "pass"
                ):
                    print("Reported incident not reproduced in this configuration.")
                    return
    finally:
        reset()
        print("Lab restored to v1")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--fly", default="flyctl")
    p.add_argument("--packages", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exclusive-disposable-lab", action="store_true", required=True)
    try:
        run(p.parse_args())
    except subprocess.CalledProcessError as e:
        print(e.stderr.decode(errors="replace")[-700:], flush=True)
        raise SystemExit(1) from None
