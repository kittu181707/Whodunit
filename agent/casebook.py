"""Single writer across web and Fly automation processes. Keep evidence off the lab."""

import argparse
import datetime as dt
import json
import os
import secrets
import subprocess
import time
from contextlib import contextmanager

from agent.capture import capture
from agent.detective import MAX_ATTEMPTS, investigate
from agent.engine import HOME, TooLarge, reset, trial
from agent.gateway import Box, GatewayError, sha
from agent.planner import Planner
from agent.scope import preflight
from agent.snapshots import checkout_record, diff, read_pair, unsupported_changes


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
def exclusive(wait=2):
    """One writer. A short wait keeps a passing board refresh from failing a patrol."""
    import fcntl

    HOME.mkdir(exist_ok=True, parents=True)
    deadline = time.monotonic() + wait
    with (HOME / ".lock").open("a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)
        yield


def writing():
    """Whether a case is being written. Readers share the lock with each other."""
    import fcntl

    HOME.mkdir(exist_ok=True, parents=True)
    with (HOME / ".lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def identify(good, current):
    return sha(
        json.dumps(
            [
                current.m["files"],
                current.m["plugins"],
                current.m["active"],
                current.m["theme"],
                current.m["php"],
                current.m["wordpress"],
                getattr(good, "digest", None),
            ],
            sort_keys=True,
        ).encode()
    )


def previous_incident(root, case):
    for path in sorted(root.glob("*/report.json"), reverse=True):
        if path.parent.name >= case["id"]:
            continue
        prior = json.loads(path.read_text(encoding="utf-8"))
        if prior.get("workspace"):
            continue
        if (
            prior.get("stage") != "Complete"
            or prior.get("state_key") != case["state_key"]
        ):
            break
        if (path.parent / "repair.json").exists():
            break
        failures = [
            r
            for r in prior["runs"]
            if r["config"] == "Latest" and r["outcome"] == "fail"
        ]
        if len(failures) == 2 and prior.get("incident"):
            return {
                "id": prior.get("repeat_of", prior["id"]),
                "step": failures[0]["step"],
                "key": prior["incident"],
                "baseline": prior.get("baseline"),
            }
        break
    return None


def group_alert(case, root):
    if case["source"] != "nightly":
        return
    if case.get("verdict") == "healthy" or case.get("repeat_of"):
        return
    case["opened"] = True
    key = sha(
        json.dumps(
            [
                case.get("state_key"),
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
        if old.get("stage") != "Complete" or not old.get("id") or old.get("workspace"):
            continue
        if old.get("incident") == key:
            case.update(opened=False, repeat_of=old.get("repeat_of", old["id"]))
        break


def attempt_budget():
    value = int(os.environ.get("WHODUNIT_ATTEMPTS", "12"))
    if not 2 <= value <= MAX_ATTEMPTS or value % 2:
        raise ValueError("Use an even attempt limit between 2 and 36")
    return value


def compare(case, good, current):
    """Decide what a connected shop's latest copy can be compared with."""
    changes = unsupported_changes(good, current)
    if changes:
        case["context"] = changes
    if diff(good, current):
        return good
    # Without a plugin change there is nothing to undo. Test the shop as it is.
    return None if changes else current


def execute(
    text,
    nightly=False,
    started=None,
    *,
    fresh=False,
    store=None,
    copy=None,
    wait=2,
):
    """Test the paired demo shop, or a connected one from its newest copy."""
    reason = preflight(text) if not (fresh or nightly) else None
    if reason:
        raise ValueError(reason)
    budget = attempt_budget()
    with exclusive(wait):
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
            if fresh and not store
            else "Checking Box backups",
            "runs": [],
            "cards": [],
            "archived": False,
            "verdict": None,
        }

        if store:
            case.update(workspace=store["id"], scenario_origin=store["origin"])
            if copy:
                case["stage"] = "Saving the shop's copy in Box"

        def save():
            case["updated"] = stamp().isoformat()
            write(folder / "report.json", case)

        save()
        if started:
            started(token)

        def play(s, g, swap, kind, n, baseline):
            # Never select another cart after a failed first control. Prices
            # become expectations only once a full checkout has succeeded.
            if baseline is None and n > 1 and case["runs"][0].get("selection"):
                baseline = {"selection": case["runs"][0]["selection"]}
            result = trial(
                s, g, swap, kind, folder / str(n), baseline, case.get("wanted")
            )
            lab = result.pop("lab", None)
            if lab and "lab" not in case:
                case["lab"] = lab
                shop = {k: s.m[k] for k in lab}
                if shop != lab:
                    case["events"].append(
                        f"The shop runs WordPress {shop['wordpress']} and PHP {shop['php']}. "
                        f"Every attempt used WordPress {lab['wordpress']} and PHP {lab['php']}."
                    )
            return result

        def php_log(n):
            path = folder / str(n) / "php.log"
            return (
                path.read_text(encoding="utf-8", errors="replace")
                if path.is_file()
                else ""
            )

        try:
            clock = time.monotonic()
            if store:
                from agent.onboarding import Workspace, upload

                box = Workspace(store["id"])
                receipt = upload(box, *copy) if copy else None
            else:
                receipt = capture()
            case["capture_s"] = round(time.monotonic() - clock, 2)
            if receipt:
                case.update(
                    stage="Verifying the new Box backup", requested=receipt["folder"]
                )
                save()
            read_start = time.monotonic()
            if not store:
                box = Box()
            good, current = read_pair(box, requested=receipt)
            case["retrieval_s"] = round(time.monotonic() - read_start, 2)
            case["state_key"] = identify(good, current)
            if store and good:
                good = compare(case, good, current)
            if nightly:
                case["previous_incident"] = previous_incident(HOME, case)
            planner = Planner()
            investigate(
                case,
                good,
                current,
                planner,
                past(box),
                play,
                save,
                budget=budget,
                php_log=php_log,
            )
            group_alert(case, HOME)
            case["elapsed_s"] = round(time.monotonic() - clock, 2)
        except Exception as exc:
            for r in case["runs"]:
                if r["outcome"] == "running":
                    r["outcome"] = "error"
            case.update(
                opened=True,
                verdict="inconclusive",
                stage="Interrupted",
                detail=(
                    "Could not create or verify a fresh backup. No older backup was tested."
                    if not case["runs"] and not isinstance(exc, TooLarge)
                    else str(exc)
                    if isinstance(exc, TooLarge)
                    else "Infrastructure error during "
                    + case["stage"]
                    + ". No plugin verdict."
                ),
                error=type(exc).__name__,
            )
            save()
            print(token, case["stage"], case["detail"], case["error"], flush=True)
            raise
        finally:
            if store and case["runs"]:
                try:
                    reset()
                except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
                    print(
                        token, "Lab reset failed. The next case resets it.", flush=True
                    )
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


def shelve():
    """Start the board again. Nothing is deleted and verified backups keep counting."""
    with exclusive():
        label = stamp().strftime("%Y%m%dT%H%M%SZ")
        target = HOME.parent / "shelved" / label
        moved = 0
        for path in sorted(HOME.glob("*/report.json")):
            # A connected shop owns its cases and removes them by disconnecting.
            if json.loads(path.read_text(encoding="utf-8")).get("workspace"):
                continue
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.parent.rename(target / path.parent.name)
            moved += 1
        print(f"Moved {moved} cases to {target}" if moved else "No cases to move.")
        try:
            box = Box()
            box.rename(box.folder("Solved"), "Solved until " + label)
            print("Past convictions are set aside in Box.")
        except (GatewayError, OSError, ValueError) as exc:
            print("Box kept the past convictions:", exc)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    a = p.add_mutually_exclusive_group(required=True)
    a.add_argument("--nightly", action="store_true")
    a.add_argument("--complaint")
    a.add_argument("--backup", action="store_true")
    a.add_argument("--refile")
    a.add_argument("--shelve", action="store_true")
    args = p.parse_args()
    if args.shelve:
        shelve()
    elif args.refile:
        import re

        if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{4}", args.refile):
            p.error("Bad case identifier")
        with exclusive():
            path = HOME / args.refile / "report.json"
            report = json.loads(path.read_text())
            if report["stage"] != "Archive pending":
                p.error("Only pending reports can be retried")
            from agent.onboarding import Workspace

            target_box = (
                Workspace(report["workspace"]) if report.get("workspace") else Box()
            )
            archive(target_box, report, path.parent, lambda: write(path, report))
    elif args.backup:
        execute("Back up and check now", fresh=True)
    else:
        execute(args.complaint or "Nightly checkout patrol", args.nightly)


if __name__ == "__main__":
    main()
