"""Self-service connections. One secret link pairs one shop with one private view."""

import datetime as dt
import hashlib
import hmac
import io
import json
import re
import secrets
import shutil
import threading
import zipfile

from agent.engine import HOME
from agent.gateway import LIMIT, sha

ROOT = HOME.parent / "stores"
TOKEN = re.compile(r"wd_([0-9a-f]{12})_[A-Za-z0-9_-]{43}")
PART = 4_000_000
STORES = 50
COPIES_PER_DAY = 12
LOCK = threading.RLock()
REASONS = {
    "connected": "First copy of this shop",
    "update": "Plugins changed",
    "restored": "Earlier plugin restored",
    "daily": "Daily check",
    "manual": "Check this shop now",
}


class Refused(ValueError):
    """A reason the shop owner can act on."""


def now():
    return dt.datetime.now(dt.UTC)


def age(stamp):
    return (now() - dt.datetime.fromisoformat(stamp)).total_seconds()


def records():
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in ROOT.glob("*/store.json")
    ]


def save(record):
    path = ROOT / record["id"] / "store.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(record), encoding="utf-8")
    temp.replace(path)
    return record


def create():
    """A pairing that no shop uses within a day is dropped."""
    with LOCK:
        kept = 0
        for record in records():
            if record["origin"] or age(record["created"]) < 86400:
                kept += 1
            else:
                shutil.rmtree(ROOT / record["id"], ignore_errors=True)
        if kept >= STORES:
            raise Refused("No free places for another shop right now.")
        key = secrets.token_hex(6)
        token = f"wd_{key}_{secrets.token_urlsafe(32)}"
        (ROOT / key).mkdir(mode=0o700, parents=True)
        save(
            {
                "id": key,
                "secret": hashlib.sha256(token.encode()).hexdigest(),
                "created": now().isoformat(),
                "origin": None,
                "name": None,
                "copies": [],
                "queued": None,
                "problem": None,
            }
        )
        return token


def find(token):
    match = TOKEN.fullmatch(token or "")
    path = match and ROOT / match[1] / "store.json"
    if not path or not path.is_file():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    given = hashlib.sha256(token.encode()).hexdigest()
    return record if hmac.compare_digest(record["secret"], given) else None


def update(key, **changes):
    with LOCK:
        path = ROOT / key / "store.json"
        if path.is_file():
            save(json.loads(path.read_text(encoding="utf-8")) | changes)


def receive(record, upload, part, parts, digest, data):
    """Collect one numbered part. Returns the whole archive once it is complete."""
    if (
        not re.fullmatch("[0-9a-f]{32}", upload)
        or not re.fullmatch("[0-9a-f]{64}", digest)
        or not 1 <= part <= parts <= LIMIT // PART + 1
        or not 0 < len(data) <= PART
    ):
        raise Refused("The copy arrived in an unexpected form. Send it again.")
    with LOCK:
        folder = ROOT / record["id"] / "incoming"
        if part == 1:
            recent = [s for s in record["copies"] if age(s) < 86400]
            if len(recent) >= COPIES_PER_DAY:
                raise Refused(
                    f"This shop already sent {COPIES_PER_DAY} copies today. Try again tomorrow."
                )
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(mode=0o700)
            (folder / "upload").write_text(upload)
        if (
            not (folder / "upload").is_file()
            or (folder / "upload").read_text() != upload
        ):
            raise Refused("A newer copy replaced this one. Send it again.")
        (folder / str(part)).write_bytes(data)
        if part < parts:
            return None
        pieces = [folder / str(n) for n in range(1, parts + 1)]
        whole = b"".join(p.read_bytes() for p in pieces if p.is_file())
        shutil.rmtree(folder)
    if len(whole) > LIMIT:
        raise Refused("The active plugins and theme are too large to test (49 MB).")
    if sha(whole) != digest:
        raise Refused("Part of the copy was lost on the way. Send it again.")
    return whole


def opened(raw):
    """Split an upload into the request, the scenario and the software archive."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as source:
            entries = {i.filename: i for i in source.infolist()}
            for name in ("request.json", "scenario.json"):
                if entries[name].file_size > 128_000:
                    raise ValueError(name)
            if sum(i.file_size for i in entries.values()) > 250_000_000:
                raise Refused("The active plugins and theme are too large to test.")
            request = json.loads(source.read("request.json"))
            scenario = json.loads(source.read("scenario.json"))
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as content:
                for name, info in entries.items():
                    if name not in ("request.json", "scenario.json"):
                        content.writestr(info, source.read(info))
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError) as exc:
        raise Refused("The copy is not a readable Whodunit archive.") from exc
    return request, scenario, output.getvalue()


def accepted(record, origin, name):
    copies = [s for s in record["copies"] if age(s) < 86400]
    stamp = now().isoformat()
    update(
        record["id"],
        origin=origin,
        name=name,
        copies=[*copies, stamp],
        queued=stamp,
        problem=None,
    )


def remove(record):
    """Delete the copies in Box first, so a failure leaves the connection usable."""
    from agent.onboarding import Workspace

    if record["origin"]:
        Workspace(record["id"]).clear()
    for path in HOME.glob("*/report.json"):
        case = json.loads(path.read_text(encoding="utf-8"))
        if case.get("workspace") == record["id"]:
            shutil.rmtree(path.parent)
    shutil.rmtree(ROOT / record["id"], ignore_errors=True)


def fix(case):
    """One earlier version that restored checkout twice. The shop decides what to do."""
    if (
        not case
        or case.get("verdict") != "solved"
        or case.get("stage") != "Complete"
        or not case.get("archived")
        or case.get("partial_search")
        or case.get("interaction_verified") is False
    ):
        return None
    for option in case.get("validated_alternatives", []):
        card = next((c for c in case["cards"] if c["slug"] == option["slug"]), {})
        if option["to"] and card.get("old") and len(option["trials"]) == 2:
            return {
                "case": case["id"],
                "slug": option["slug"],
                "from": option["from"],
                "to": option["to"],
            }
    return None


def describe(record, cases, health):
    """What the owner sees on the board and in WordPress. Never includes the secret."""
    latest = cases[0] if cases else None
    closed = latest and latest["stage"] in (
        "Complete",
        "Archive pending",
        "Interrupted",
    )
    queued = record["queued"] and age(record["queued"]) < 2400
    if latest and not closed:
        state = "checking"
    elif queued:
        state = "queued"
    elif not record["origin"]:
        state = "waiting"
    elif record["problem"] or record["queued"]:
        state = "problem"
    else:
        state = "ready"
    return {
        "state": state,
        "problem": record["problem"]
        or (
            "The check did not start. Send a new copy." if state == "problem" else None
        ),
        "origin": record["origin"],
        "name": record["name"],
        "copied": record["copies"][-1] if record["copies"] else None,
        "health": health["state"],
        "case": latest
        and {
            key: latest.get(key)
            for key in ("id", "stage", "verdict", "detail", "started")
        },
        "fix": fix(latest),
    }
