"""Select non-sensitive fields from a private test run and validate its counts."""

import argparse
import json
from pathlib import Path

from gateway import sha


def require(value):
    if not value:
        raise ValueError("Inconsistent or incomplete trial evidence")


def project(case):
    rows = case["runs"]
    require(2 <= len(rows) <= 12 and len(rows) % 2 == 0)
    require([r["n"] for r in rows] == list(range(1, len(rows) + 1)))
    fields = (
        "n",
        "config",
        "reverted",
        "attempt",
        "outcome",
        "step",
        "totals",
        "restore_s",
        "seconds",
    )
    runs = [{k: r[k] for k in fields} for r in rows]
    for a, b in zip(runs[::2], runs[1::2], strict=True):
        require(a["attempt"] == 1 and b["attempt"] == 2)
        require(a["outcome"] in ("pass", "fail"))
        require(
            all(
                a[k] == b[k]
                for k in ("config", "reverted", "outcome", "step", "totals")
            )
        )
        if a["outcome"] == "pass":
            require(
                a["totals"] == case["baseline"]["totals"] and a["step"] == "Place order"
            )
    evidence = case.get("evidence", {})
    if case.get("synthetic"):
        require(
            sha(json.dumps(case["reveal"], sort_keys=True).encode())
            == case["commitment"]
        )
    else:
        require(case["archived"] and case["stage"] == "Complete")
        require(
            set(evidence)
            == {
                f"{r['n']:02d}-{name}"
                for r in runs
                for name in ["checkout.png", "checkout.webm", "php.log"]
            }
        )
    selected = (
        "id",
        "source",
        "current",
        "verified_by",
        "synthetic",
        "reveal",
        "commitment",
        "verdict",
        "model",
        "validated_alternatives",
        "elapsed_s",
        "retrieval_s",
        "capture_s",
        "note_source",
    )
    return {k: case[k] for k in selected if k in case} | {
        "runs": runs,
        "files_read_back": len(evidence),
        "evidence_bytes": sum(f["bytes"] for f in evidence.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    raw = args.report.read_bytes()
    observation = project(json.loads(raw))
    observation["source_sha256"] = sha(raw)
    args.dest.write_text(json.dumps(observation, indent=2) + "\n", encoding="utf-8")
    print(
        observation["current"],
        observation["verdict"],
        len(observation["runs"]),
        "attempts",
        observation["files_read_back"],
        "archived artifacts",
    )
