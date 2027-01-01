"""Owner CLI for one offline, migration-free directory swap on a disposable shop.

The agent and the private backup socket have no command to approve or apply.
Box and the Fly operator are trusted. Pause shop traffic and writers before use.
"""

import argparse
import ctypes
import json
import os
import re
import time

from agent.gateway import Box, sha
from agent.snapshots import (
    checkout_record,
    compatible,
    diff,
    passed,
    read_pair,
    request_mismatch,
)
from lab.trees import tree_digest
from store.backup import SITE, archive, dump, run, schema, settings
from store.maintenance import demo_only, freeze, order_proof, software

ROOT = SITE.parent / "repairs"


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(value):
    return sha(json.dumps(value, sort_keys=True).encode())


def persist(folder, data):
    tmp = folder / "next.tmp"
    with tmp.open("w") as out:
        json.dump(data, out, indent=2)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(folder / "state.json")
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def fingerprint(root):
    require(root.is_dir() and not root.is_symlink(), "Unsafe plugin root")
    entries = sorted(root.rglob("*"), key=lambda p: p.as_posix())
    require(not any(p.is_symlink() for p in entries), "No links allowed")
    return tree_digest(
        (p.relative_to(root).as_posix(), p.read_bytes()) for p in entries if p.is_file()
    )


def swap(a, b):
    # Linux renameat2(RENAME_EXCHANGE) avoids a missing-plugin window.
    api = ctypes.CDLL(None, use_errno=True)
    if api.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2):
        raise OSError(ctypes.get_errno(), "Atomic exchange unavailable")


def package(snapshot, slug):
    prefix = f"wp-content/plugins/{slug}/"
    files = {
        k[len(prefix) :]: v for k, v in snapshot.members.items() if k.startswith(prefix)
    }
    require(
        files
        and all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", part)
            for name in files
            for part in name.split("/")
        ),
        "Only standard directory plugins",
    )
    return files


def qualify(case, slug):
    require(
        case.get("archived")
        and case["stage"] == "Complete"
        and case["verdict"] == "solved"
        and not case.get("synthetic")
        and not case.get("scenario_origin")
        and not case.get("published_reproduction")
        and not case.get("partial_search")
        and case.get("interaction_verified") is not False,
        "No verified repair",
    )
    require(
        not request_mismatch(case),
        "Requested item or coupon did not match the tested cart",
    )
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}", slug), "Bad plugin")
    (card,) = [
        c for c in case["cards"] if c["slug"] == slug and c["status"] == "guilty"
    ]
    require(
        card["old"] and card["old"] != card.get("new") and card["migration"] is False,
        "Removal or unknown migration requires manual review",
    )
    rows = case["runs"]
    latest = [r for r in rows if r["config"] == "Latest"]
    require(
        len(latest) == 2
        and latest[0]["step"] == latest[1]["step"]
        and all(
            r["outcome"] == "fail"
            and r["backup"] == case["current"]
            and not r["reverted"]
            for r in latest
        ),
        "Failure not repeated",
    )
    for label in ("Control", "Revert " + card["id"]):
        trials = [r for r in rows if r["config"] == label]
        expected = (
            sorted(c["slug"] for c in case["cards"]) if label == "Control" else [slug]
        )
        require(
            all(sorted(r["reverted"]) == expected for r in trials),
            "Unexpected trial changes",
        )
        proof = checkout_record(case)
        proof["runs"] = [r | {"config": "Latest", "reverted": []} for r in trials]
        require(passed(proof), "Repair must pass twice with matching receipts")
    return card


def approve(plan, decision, now, current):
    require(decision == digest(plan), "Approve the exact plan digest")
    require(plan["created"] <= now < plan["expires"], "Expired approval")
    require(plan["state"] == current, "Store changed. Open a new case.")


def change(folder, record, plugin, decision, live, exchange=swap):
    plan = record["plan"]
    require(record["phase"] == "pending", "Decision already used")
    standby = folder / "alternate"
    require(
        fingerprint(plugin) == plan["broken"]
        and fingerprint(standby) == plan["repair"],
        "Plugin files changed",
    )
    current = live()
    approve(plan, decision, time.time(), current)
    record.update(phase="switching", approved_at=time.time(), approval=decision)
    persist(folder, record)
    exchange(plugin, standby)
    record.update(phase="awaiting check")
    persist(folder, record)


def finish(folder, record, plugin, verified, exchange=swap, *, publish=True):
    require(
        record["phase"] in ("switching", "awaiting check", "recovering"),
        "Nothing to recover",
    )
    plan = record["plan"]
    standby = folder / "alternate"
    try:
        pair = (fingerprint(plugin), fingerprint(standby))
        require(
            pair
            in ((plan["repair"], plan["broken"]), (plan["broken"], plan["repair"])),
            "Unexpected files",
        )
        if (
            verified
            and record["phase"] == "awaiting check"
            and pair[0] == plan["repair"]
        ):
            record["phase"] = "verified"
        else:
            record["phase"] = "recovering"
            persist(folder, record)
            if pair[0] != plan["broken"]:
                exchange(plugin, standby)
            require(
                fingerprint(plugin) == plan["broken"],
                "Could not recover original files",
            )
            record["phase"] = "original files restored"
    except Exception:
        record["phase"] = "manual intervention"
        raise
    finally:
        if publish:
            persist(folder, record)


def live():
    raw = archive(settings(run)[0])
    return {
        "orders": order_proof(),
        "software": software(raw),
        "database": sha(dump()),
        "content": sha(raw),
        "schema": schema(),
        "php": run("php", "-r", "echo PHP_VERSION;").decode(),
        "wordpress": run("wp", "core", "version").decode().strip(),
    }


def report(box, token):
    require(re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{4}", token), "Invalid case")
    (row,) = [
        r for r in box.items(box.folder("Cases", token)) if r["name"] == "report.json"
    ]
    obj = json.loads(box.get(row["id"], 1_000_000))
    require(obj["id"] == token, "Mismatched case")
    return obj


def prepare(folder, box, token, slug):
    case = report(box, token)
    card = qualify(case, slug)
    good, latest = read_pair(box)
    require(
        good
        and case["backups"] == [good.folder, latest.folder]
        and latest.digest == case["manifest_sha256"]
        and good.verified_by == case["verified_by"],
        "Stale case",
    )
    require(
        good.m["schema"] == latest.m["schema"]
        and latest.m["updates"][slug]
        == {"from": card["old"], "to": card["new"], "migration": False},
        "Migration not excluded",
    )
    require(
        compatible(good, latest) and slug in latest.m["active"],
        "Incompatible software or inactive target",
    )
    observed = diff(good, latest)
    require(
        len(observed) == 1
        and observed[0]["slug"] == slug
        and observed[0]["change"] == "updated"
        and observed[0]["old"] == card["old"]
        and observed[0]["new"] == card["new"]
        and observed[0]["migration"] is False
        and len(case["cards"]) == 1,
        "Automatic exchange requires one reviewed version change",
    )
    state = live()
    require(
        state
        == {
            "orders": state["orders"],
            "software": tree_digest(sorted(latest.members.items())),
            "database": sha(latest.db),
            "content": latest.m["files"]["content.zip"]["sha256"],
            **{k: latest.m[k] for k in ("php", "wordpress", "schema")},
        },
        "Live shop differs from tested snapshot",
    )
    before = tree_digest(sorted(package(latest, slug).items()))
    files = package(good, slug)
    after = tree_digest(sorted(files.items()))
    require(before != after, "No content change")
    prefix = f"wp-content/plugins/{slug}/"
    merged = {k: v for k, v in latest.members.items() if not k.startswith(prefix)}
    merged.update({prefix + k: v for k, v in files.items()})
    t = int(time.time())
    plan = {
        "case": token,
        "slug": slug,
        "from": card["new"],
        "to": card["old"],
        "broken": before,
        "repair": after,
        "repaired_software": tree_digest(sorted(merged.items())),
        "created": t,
        "expires": t + 1800,
        "state": state,
        "reference": good.digest,
        "manifest": latest.digest,
        "baseline": digest(case["baseline"]),
        "failure": next(r["step"] for r in case["runs"] if r["config"] == "Latest"),
        "trials": [
            r["n"] for r in case["runs"] if r["config"] == "Revert " + card["id"]
        ],
    }
    folder.mkdir(mode=0o700)
    for name, data in files.items():
        path = folder / "alternate" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    record = {"phase": "pending", "plan": plan}
    persist(folder, record)
    return record


def ensure_safe(record, plugin, state):
    plan = record["plan"]
    require(record.get("approval") == digest(plan), "Missing exact approval")
    expected = plan["state"]
    before = all(
        state[k] == expected[k]
        for k in ("database", "schema", "wordpress", "php", "orders")
    )
    pair = fingerprint(plugin)
    expected_tree = {
        plan["broken"]: expected["software"],
        plan["repair"]: plan["repaired_software"],
    }.get(pair)
    require(
        before and expected_tree and state["software"] == expected_tree,
        "Database, runtime, or plugin set drift",
    )


def guarded_finish(folder, record, plugin, ok):
    import datetime as dt

    try:
        with freeze() as held:
            ensure_safe(record, plugin, live())
            held()
            record["restored_at"] = dt.datetime.now(dt.UTC).isoformat()
            finish(folder, record, plugin, ok, publish=False)
            after = live()
            ensure_safe(record, plugin, after)
            held()
            record["database_unchanged"] = True
            record["preserved_orders"] = after["orders"]["count"]
    except Exception:
        record["phase"] = "manual intervention"
        record.pop("database_unchanged", None)
        record.pop("preserved_orders", None)
        raise
    finally:
        persist(folder, record)


def dispatch(a):
    demo_only()
    require(re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{4}", a.case), "Invalid case")
    folder = ROOT / a.case
    if a.action in {"prepare", "approve"}:
        for existing in ROOT.glob("*/state.json"):
            if existing.parent != folder:
                phase = json.loads(existing.read_text())["phase"]
                require(
                    phase
                    not in {
                        "switching",
                        "awaiting check",
                        "recovering",
                        "manual intervention",
                        "original files restored",
                    },
                    "Resolve the earlier operation first",
                )
    if a.action == "prepare":
        record = prepare(folder, Box(), a.case, a.value)
    else:
        record = json.loads((folder / "state.json").read_text())
        plan = record["plan"]
        plugin = SITE / "wp-content/plugins" / plan["slug"]
        if a.action == "record-recovery":
            require(
                record["phase"] == "original files restored", "No recovery to check"
            )
            box = Box()
            result = report(box, a.value)
            _, current = read_pair(box)
            require(
                result["stage"] == "Complete"
                and result["requested"] == current.folder
                and result["manifest_sha256"] == current.digest
                and current.m["plugins"].get(plan["slug"]) == plan["from"]
                and result["started"] > record["restored_at"],
                "Not a fresh recovery check",
            )
            record.update(recovery_check=a.value, recovery_verdict=result["verdict"])
            intact = (
                live() == plan["state"]
                and sha(current.db) == plan["state"]["database"]
                and current.m["files"]["content.zip"]["sha256"]
                == plan["state"]["content"]
            )
            if not intact:
                record.pop("database_unchanged", None)
                record.pop("preserved_orders", None)
            record["phase"] = (
                (
                    "restored checkout passed"
                    if passed(checkout_record(result))
                    else "original files restored checkout unresolved"
                )
                if intact
                else "manual intervention"
            )
        if a.action == "reject":
            require(record["phase"] == "pending", "No pending decision")
            require(a.value == digest(plan), "Reject the exact plan digest")
            record["phase"] = "rejected"
        if a.action == "approve":
            require("repaired_software" in plan, "Prepare a new reviewed proposal")
            require(a.value == digest(plan), "Mismatched approval")
            box = Box()
            qualify(report(box, a.case), plan["slug"])
            reference, latest = read_pair(box)
            require(
                reference
                and reference.digest == plan["reference"]
                and latest.digest == plan["manifest"],
                "Backups changed since review",
            )
            try:
                with freeze() as held:

                    def locked_state():
                        state = live()
                        held()
                        return state

                    change(folder, record, plugin, a.value, locked_state)
                    ensure_safe(record, plugin, live())
            except Exception:
                if record["phase"] in ("switching", "awaiting check"):
                    record["phase"] = "manual intervention"
                    persist(folder, record)
                raise
        if a.action in ("verify", "recover"):
            require(
                record["phase"] in ("switching", "awaiting check", "recovering"),
                "No unfinished repair",
            )
            ok = False
            if a.action == "verify":
                try:
                    box = Box()
                    result = report(box, a.value)
                    ref, current = read_pair(box)
                    state = live()
                    ok = bool(
                        ref is current
                        and ref.verified_by == a.value
                        and result["requested"] == current.folder
                        and passed(checkout_record(result))
                        and digest(result["baseline"]) == plan["baseline"]
                        and state["content"]
                        == current.m["files"]["content.zip"]["sha256"]
                        and state["database"]
                        == plan["state"]["database"]
                        == sha(current.db)
                        and state["schema"] == plan["state"]["schema"]
                        and current.m["plugins"][plan["slug"]] == plan["to"]
                        and result["started"]
                        > time.strftime(
                            "%Y-%m-%dT%H:%M:%S", time.gmtime(record["approved_at"])
                        )
                    )
                    record["post_check"] = a.value
                except Exception as error:
                    record["verification_error"] = type(error).__name__
                    persist(folder, record)
                    raise
            # A migration, concurrent order or third party edit invalidates automatic recovery.
            if a.action == "recover":
                require(
                    record.get("approval") == a.value == digest(plan),
                    "Mismatched recovery",
                )
            guarded_finish(folder, record, plugin, ok)
        persist(folder, record)
    print(json.dumps(record), flush=True)
    print("Plan", digest(record["plan"]), flush=True)
    box = Box()
    dest = box.folder("Repairs", a.case)
    name = record["phase"].replace(" ", "-") + ".json"
    if not any(i["name"] == name for i in box.items(dest)):
        box.put(dest, name, json.dumps(record).encode())


if __name__ == "__main__":
    import fcntl

    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument(
        "action",
        choices=[
            "prepare",
            "approve",
            "reject",
            "verify",
            "recover",
            "status",
            "record-recovery",
        ],
    )
    p.add_argument("case")
    p.add_argument("value", nargs="?", default="")
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dispatch(p.parse_args())
