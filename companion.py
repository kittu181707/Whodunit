"""Project private case observations into owner answers. Never execute model text."""

import datetime as dt
import json
import re
import threading
from pathlib import Path

from casebook import write
from snapshots import checkout_record, passed

LOCK = threading.Lock()
PRIVATE = re.compile(
    r"@|https?://|\bsk-[\w-]+|\d{7,}|\b(password|secret|token|api key)\b", re.IGNORECASE
)


def qualified(c):
    try:
        return (
            c.get("stage") == "Complete"
            and c.get("archived")
            and passed(checkout_record(c))
        )
    except (KeyError, TypeError, ValueError):
        return False


def health(cases):
    if not cases:
        return {"state": "No check yet"}
    latest = cases[0]
    verified = next((c for c in cases if qualified(c)), None)
    rows = [r for r in latest.get("runs", []) if r["config"] == "Latest"]
    failed = len(rows) == 2 and all(r["outcome"] == "fail" for r in rows)
    state = (
        "Checkout passed"
        if verified is latest
        else "Checkout failed"
        if failed
        else "Needs review"
    )
    if latest.get("stage") not in {"Complete", "Archive pending", "Interrupted"}:
        state = "Checking checkout"
    elif latest.get("stage") != "Complete":
        state = "Needs review"
    age = None
    if verified:
        age = (
            dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(verified["started"])
        ).total_seconds() / 3600
        if age > 24 and latest is verified:
            state = "Check overdue"
    return {
        "state": state,
        "id": latest["id"],
        "time": latest.get("started"),
        "last_pass": verified and verified["started"],
        "reference": verified and verified["current"],
        "alert": latest.get("repeat_of", latest["id"])
        if state in ("Needs review", "Checkout failed", "Check overdue")
        else None,
    }


TOPICS = {
    "history": r"\b(before|prior|past|again|previous|history|similar|earlier|repeat)\b",
    "orders": r"\b(database|order[s]? (?:safe|preserved|lost)|lose|lost|data|preserv\w+)\b",
    "repair": r"\b(repair\w*|fix\w*|undo|roll ?back|restore\w*|recover\w*|approv\w*|safe)\b",
    "cart": r"\b(amount|receipt|total|price|how much|item|product|discount)\b",
    "evidence": r"\b(test\w*|experiment\w*|evidence|proof|video\w*|trial\w*)\b",
    "health": r"\b(health\w*|status|now|current|latest|today)\b",
    "changes": r"\b(chang\w*|updat\w*|plugins?|version\w*)\b",
    "why": r"\b(why|happen\w*|cause|issue|fail\w*|wrong|broke\w*|explain)\b",
}


def respond(question, case, cases, previous, router=None, *, status=None):
    text = " ".join(question.split())
    if not text or PRIVATE.search(text):
        raise ValueError(
            "Leave customer information, URLs and credentials out of questions."
        )
    topic = next(
        (
            key
            for key, expression in TOPICS.items()
            if re.search(expression, text, re.IGNORECASE)
        ),
        None,
    )
    if (
        not topic
        and previous
        and re.search(r"\b(it|that|more|those|them|details)\b", text, re.IGNORECASE)
    ):
        topic = previous[-1]["topic"]
    model = None
    if not topic and router:
        try:
            planner = router()
        except (ValueError, RuntimeError, OSError):
            planner = None
        if planner is None:
            return {
                "question": text,
                "answer": "The model is unavailable. Ask about tests, repairs, changes, or the last successful checkout.",
                "topic": "unknown",
                "model": None,
                "references": [],
            }
        topic = planner.ask(
            "Choose the topic of this owner's question. Use unknown if unrelated. Never authorize any operation.",
            {
                "question": text,
                "last_topic": previous[-1]["topic"] if previous else None,
            },
            [*TOPICS, "unknown"],
        )
        if topic:
            model = planner.name
    cards = case.get("cards", [])
    repair = case.get("repair", {})
    references = []
    if topic == "history":
        slugs = {c["slug"] for c in cards}
        prior = [
            other
            for other in cases
            if other["id"] < case["id"]
            and other.get("stage") == "Complete"
            and other.get("archived")
            and other.get("validated_alternatives")
            and any(a["slug"] in slugs for a in other["validated_alternatives"])
        ]
        references = [c["id"] for c in prior[:3]]
        answer = (
            " ".join(
                o["started"][:10]
                + " · "
                + o["detail"]
                + " "
                + o.get("repair", {}).get("phase", "No repair receipt.")
                for o in prior[:3]
            )
            or "I found no earlier validated remedy for these changes in this store's case files."
        )
    elif topic == "orders":
        answer = (
            "The complete database matched the pre-repair snapshot when it was checked."
            if repair.get("database_unchanged") is True
            else "The tests only use copies. I have no proof that the store database stayed unchanged after a repair."
        )
    elif topic == "repair":
        answer = (
            f"{repair['slug']} · {repair['phase']}."
            if repair
            else " ".join(
                f"{a['slug']} → {a['to'] or 'removed in lab'} passed trials {', '.join(map(str, a['trials']))}. Owner review is required."
                for a in case.get("validated_alternatives", [])
            )
            or "There is no validated repair for this case."
        )
        if repair.get("recovery_check"):
            references.append(repair["recovery_check"])
        elif repair.get("check"):
            references.append(repair["check"])
    elif topic == "cart":
        b = case.get("baseline")
        answer = (
            (
                f"Control cart · {b['selection']['name']}. Before discount {b['totals']['before']}. Receipt {b['totals']['receipt']}. "
                + ("Coupon applied." if b["selection"]["coupon"] else "Checkout only.")
            )
            if b
            else "No reliable control receipt is available."
        )
    elif topic == "evidence":
        answer = (
            " ".join(
                f"{r['n']}. {r['config']} · {r['outcome']}"
                + (" at " + r["step"] if r["outcome"] == "fail" else "")
                + "."
                for r in case["runs"]
            )
            or "No experiment recorded."
        )
    elif topic == "changes":
        answer = (
            ", ".join(case.get("unsupported", []))
            or ", ".join(
                f"{c['slug']} · {c['old'] or 'added'} → {c['new']}" for c in cards
            )
            or "No plugin versions changed in this comparison."
        )
    elif topic == "health":
        h = status or health(cases)
        answer = (
            h["state"] + ". Last verified checkout · " + (h["last_pass"] or "none yet")
        )
        references = [h["id"]]
    elif topic == "why":
        answer = case.get("detail") or case["stage"]
    else:
        answer = "I can explain the cause, previous incidents, tests, receipt totals and repair status. Use New case to run an investigation."
    return {
        "question": text,
        "answer": answer,
        "topic": topic or "unknown",
        "model": model,
        "references": references,
    }


def remember(root: Path, case, cases, question, router=None, *, status=None):
    path = root / case["id"] / "discussion.json"
    with LOCK:
        previous = (
            json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        )
        response = respond(question, case, cases, previous, router, status=status)
        history = [*previous, response][-24:]
        write(path, history)
        return history
