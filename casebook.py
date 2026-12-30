"""Single writer across web and Fly automation processes. Keep evidence off the lab."""

import argparse
import datetime as dt
import json
import os
import secrets
import time
from contextlib import contextmanager

from capture import capture
from detective import investigate
from engine import HOME, trial
from gateway import Box, sha
from planner import Planner
from scope import preflight
from snapshots import checkout_record, read_pair


def stamp():
    return dt.datetime.now(dt.UTC)


def write(path, case):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def past(box):
    result = set()
    for row in box.items(box.folder("Solved")):
        if row["type"] == "file" and row["name"].endswith(".json"):
            try:
                memory = json.loads(box.get(row["id"], 4096))
                if isinstance(memory, list):
                    result.update(k for k in memory if isinstance(k, str))
            except ValueError:
                continue
    return result


def archive(box, case, folder, save):
    parent = case.get("box") or box.folder(
        "Cases" if case["opened"] else "Patrol", case["id"]
    )
    case["box"] = parent
    known = {i["name"]: i["id"] for i in box.items(parent)}
    case["evidence"] = {}
    for r in case["runs"]:
        for name in ("checkout.webm", "checkout.png", "php.log"):
            path = folder / str(r["n"]) / name
            if not path.exists():
                continue
            remote = f"{r['n']:02d}-{name}"
            data = path.read_bytes() or b"No PHP errors recorded.\n"
            file_id = known.get(remote) or box.put(parent, remote, data)
            if box.get(file_id, len(data)) != data:
                raise ValueError("Evidence read-back mismatch")
            case["evidence"][remote] = {"bytes": len(data), "sha256": sha(data)}
    if (
        case.get("verdict") == "solved"
        and case.get("interaction_verified") is not False
    ):
        solved = box.folder("Solved")
        name = case["id"] + ".json"
        if name not in {i["name"] for i in box.items(solved)}:
            box.put(
                solved,
                name,
                json.dumps(
                    [c["slug"] for c in case["cards"] if c["status"] == "guilty"]
                ).encode(),
            )
    record = checkout_record(case)
    if record:
        checks = box.folder("Checks")
        key = f"{record['folder']}-{case['id']}.json"
        if key not in {i["name"] for i in box.items(checks)}:
            box.put(checks, key, json.dumps(record).encode())
    case.update(stage="Complete", archived=True)
    if "report.json" not in known:
        box.put(parent, "report.json", json.dumps(case, indent=2).encode())
    save()


@contextmanager
def exclusive():
    import fcntl

    HOME.mkdir(exist_ok=True, parents=True)
    with (HOME / ".lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def group_alert(case, root):
    if case["source"] != "nightly":
        return
    if case.get("verdict") == "healthy":
        return
    case["opened"] = True
    key = sha(
        json.dumps(
            [
                case.get("verdict"),
                case.get("detail"),
                [
                    (r["step"], r["outcome"])
                    for r in case["runs"]
                    if r["config"] == "Latest"
                ],
            ],
            sort_keys=True,
        ).encode()
    )
    case["incident"] = key
    for p in sorted(root.glob("*/report.json"), reverse=True):
        if p.parent.name >= case["id"]:
            continue
        old = json.loads(p.read_text(encoding="utf-8"))
        if old.get("stage") != "Complete" or not old.get("id"):
            continue
        if old.get("incident") == key:
            case.update(opened=False, repeat_of=old.get("repeat_of", old["id"]))
        break


def execute(text, nightly=False, started=None, *, fresh=False):
    reason = preflight(text) if not (fresh or nightly) else None
    if reason:
        raise ValueError(reason)
    with exclusive():
        t = stamp()
        token = t.strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(2)
        folder = HOME / token
        folder.mkdir(mode=0o700)
        case = {
            "id": token,
            "source": "backup" if fresh else "nightly" if nightly else "owner",
            "opened": not nightly,
            "complaint": text,
            "started": t.isoformat(),
            "stage": "Creating a store backup in Box"
            if fresh
            else "Checking Box backups",
            "runs": [],
            "cards": [],
            "archived": False,
            "verdict": None,
        }

        def save():
            case["updated"] = stamp().isoformat()
            write(folder / "report.json", case)

        save()
        if started:
            started(token)

        def play(s, g, swap, kind, n, baseline):
            return trial(s, g, swap, kind, folder / str(n), baseline)

        try:
            clock = time.monotonic()
            receipt = capture()
            case["capture_s"] = round(time.monotonic() - clock, 2)
            if receipt:
                case.update(
                    stage="Verifying the new Box backup", requested=receipt["folder"]
                )
                save()
            read_start = time.monotonic()
            box = Box()
            good, current = read_pair(box, requested=receipt)
            case["retrieval_s"] = round(time.monotonic() - read_start, 2)
            planner = Planner()
            investigate(case, good, current, planner, past(box), play, save)
            group_alert(case, HOME)
            case["elapsed_s"] = round(time.monotonic() - clock, 2)
        except Exception as exc:
            for r in case["runs"]:
                if r["outcome"] == "running":
                    r["outcome"] = "error"
            case.update(
                verdict="inconclusive",
                stage="Interrupted",
                detail=(
                    "Could not create or verify a fresh backup. No older backup was tested."
                    if not case["runs"]
                    else "Infrastructure error during "
                    + case["stage"]
                    + ". No plugin verdict."
                ),
                error=type(exc).__name__,
            )
            save()
            print(token, case["stage"], case["detail"], case["error"], flush=True)
            raise
        case.update(stage="Filing evidence in Box", finished=stamp().isoformat())
        save()
        try:
            archive(box, case, folder, save)
        except Exception as exc:
            case.update(
                stage="Archive pending", archived=False, error=type(exc).__name__
            )
            save()
            raise
        print(token, case["verdict"], case["model"], case["box"], flush=True)
        return case


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    a = p.add_mutually_exclusive_group(required=True)
    a.add_argument("--nightly", action="store_true")
    a.add_argument("--complaint")
    a.add_argument("--backup", action="store_true")
    a.add_argument("--refile")
    args = p.parse_args()
    if args.refile:
        import re

        if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{4}", args.refile):
            p.error("Bad case identifier")
        with exclusive():
            path = HOME / args.refile / "report.json"
            report = json.loads(path.read_text())
            if report["stage"] != "Archive pending":
                p.error("Only pending reports can be retried")
            archive(Box(), report, path.parent, lambda: write(path, report))
    elif args.backup:
        execute("Back up and check now", fresh=True)
    else:
        execute(args.complaint or "Nightly checkout patrol", args.nightly)
