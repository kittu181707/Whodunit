"""Synthetic evidence only. Run this file with either revision on PYTHONPATH."""

import argparse
import itertools
import json
from collections import Counter
from types import SimpleNamespace

from agent.detective import investigate
from agent.planner import Planner


def evaluate(size, labels, category, budget):
    keys = [f"p{i}" for i in range(size)]

    def snap(version):
        return SimpleNamespace(
            name=version,
            folder=version,
            m={"plugins": dict.fromkeys(keys, version), "active": keys},
        )

    good, current = snap("1"), snap("2")
    case = {"source": "owner", "runs": [], "complaint": "Guest checkout failed"}
    planner = Planner.__new__(Planner)
    planner.name = "simulation"
    planner.events = []
    planner.ask = lambda *_: None
    targets = {keys[i] for i in labels}

    def play(snapshot, reference, swap, kind, num, baseline):
        if snapshot is not current:
            raise AssertionError("changed database")
        passed = bool(targets.intersection(swap))
        if category == "independent":
            passed = targets.issubset(swap)
        if category == "intermittent" and num == 4:
            passed = True
        outcome = "pass" if passed else "fail"
        return {
            "outcome": outcome,
            "step": "Place order" if passed else "Guest details",
            "selection": {"coupon": None},
            "totals": {"total": "simulation"},
        }

    investigate(case, good, current, planner, set(), play, lambda: None, budget=budget)
    hits = {c["slug"] for c in case["cards"] if c["status"] == "guilty"}
    result = "inconclusive"
    if hits:
        if (
            category in ("independent", "intermittent", "insufficient")
            or not hits <= targets
        ):
            result = "false"
        elif hits == targets and (len(hits) == 1 or case.get("interaction_verified")):
            result = "exact"
        else:
            result = "partial"
    return result, len(case["runs"])


def matrix(limit):
    summary = {}

    def add(category, size, label, budget=limit):
        result, count = evaluate(size, label, category, budget)
        totals = summary.setdefault(f"{category}-{size}", Counter())
        totals.update({result: 1, "cases": 1, "attempts": count})

    for size in (2, 4, 5, 6, 7, 8, 16, 64):
        for n in range(size):
            add("single", size, [n])
    for size in (3, 8, 16):
        for pair in itertools.combinations(range(size), 2):
            for category in ("interaction", "independent"):
                add(category, size, pair)
    for n in range(8):
        add("intermittent", 8, [n])
        add("insufficient", 8, [n], 4)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=12)
    print(json.dumps(matrix(parser.parse_args().budget), indent=2))
