"""Run Whodunit over observed extension trials, never supplying a culprit or verdict."""

import argparse
import json
from types import SimpleNamespace

from agent.detective import investigate
from agent.engine import validate_result
from agent.planner import Planner


def assess(data):
    packages = sorted({f for observation in data for f in observation["group"]})
    # Downloads use <slug>.<version>.zip
    inventory = dict(f.removesuffix(".zip").split(".", 1) for f in packages)

    def snap(name, plugins):
        return SimpleNamespace(
            m={"plugins": plugins, "active": list(plugins)}, name=name, folder=None
        )

    case = {"source": "nightly", "runs": [], "opened": False, "offline_replay": True}
    seen = set()

    def play(s, g, swap, kind, n, baseline):
        wanted = set(inventory) - set(swap)
        attempt = case["runs"][-1]["attempt"]
        (row,) = [
            r
            for r in data
            if {f.split(".", 1)[0] for f in r["group"]} == wanted
            and r["attempt"] == attempt
        ]
        if id(row) in seen:
            raise ValueError("An observation cannot be reused")
        seen.add(id(row))
        return validate_result(row["result"], baseline)

    planner = Planner.__new__(Planner)
    planner.events = []
    planner.name = "Offline evidence replay"
    planner.ask = lambda *args: None
    investigate(
        case,
        snap("control", {}),
        snap("combined", inventory),
        planner,
        set(),
        play,
        lambda: None,
    )
    if len(seen) != len(data):
        raise ValueError("Unconsumed observations")
    return case


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("report", type=argparse.FileType("r", encoding="utf-8"))
    result = assess(json.load(p.parse_args().report))
    print(result["verdict"], result["detail"], "attempts", len(result["runs"]))
