"""Run synthetic selector benchmarks and inspect local, real report folders."""

import json
import statistics
import sys
import time
from pathlib import Path


def synthetic():
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / "tests")]
    from test_detective import evaluate

    t = time.process_time()
    groups = {}
    for count in (5, 6, 7, 8, 16, 64):
        rows = []
        for pos in range(1, count + 1):
            key = f"p{pos}"
            case = evaluate(
                lambda _, swap, n, slug=key: "pass" if slug in swap else "fail", count
            )
            singles = [c["slug"] for c in case["cards"] if c["status"] == "guilty"]
            rows.append(
                (
                    len(case["runs"]),
                    int(singles == [key]),
                    int(bool(singles) and singles != [key]),
                    int(case["verdict"] == "inconclusive"),
                    min(12, 4 + 2 * pos),
                    int(pos <= 4),
                )
            )
        groups[count] = dict(
            zip(
                [
                    "attempts",
                    "correct",
                    "incorrect",
                    "inconclusive",
                    "linear_attempts",
                    "linear_correct",
                ],
                map(sum, zip(*rows, strict=True)),
                strict=True,
            )
        )
    return {
        "synthetic_single_fault": groups,
        "selector_process_seconds": round(time.process_time() - t, 4),
    }


def measure(folder):
    case = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    rows = case["runs"]
    restores = [r["restore_s"] for r in rows if "restore_s" in r]
    files = [
        folder / str(r["n"]) / name
        for r in rows
        for name in ("checkout.webm", "checkout.png", "php.log")
    ]
    return {
        "case": folder.name,
        "verdict": case["verdict"],
        "model": case.get("model"),
        "attempts": len(rows),
        "capture_s": case.get("capture_s"),
        "retrieval_s": case.get("retrieval_s"),
        "elapsed_s": case.get("elapsed_s"),
        "restore_mean_s": round(statistics.mean(restores), 2) if restores else None,
        "files": sum(p.is_file() for p in files),
        "expected_files": len(files),
        "evidence_bytes": sum(p.stat().st_size for p in files if p.is_file()),
        "box_readbacks": len(case.get("evidence", {})),
    }


if __name__ == "__main__":
    if sys.argv[1:]:
        for folder in sys.argv[1:]:
            print(json.dumps(measure(Path(folder))))
    else:
        print(json.dumps(synthetic(), indent=2))
