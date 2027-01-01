"""Project private case observations into owner answers. Never execute model text."""

import datetime as dt
import json
import re
import threading
from pathlib import Path

from agent.casebook import write
from agent.snapshots import checkout_record, passed, request_mismatch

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


def health(cases, *, daily=True):
    """A connected shop sends copies when something changes, so age alone is no alarm."""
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
        if daily and age > 24 and latest is verified:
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


def owner_feed(snapshot):
    """Small owner-only projection without orders, commands or scenario access."""
    rows = []
    events = []
    h = snapshot["health"]
    if h.get("alert"):
        events.append({"id": h["alert"] + "/" + h["state"], "kind": "incident"})
    for c in snapshot["cases"]:
        if (
            not c.get("opened", True)
            or c.get("scenario_origin")
            or c.get("synthetic")
            or c.get("published_reproduction")
        ):
            continue
        if (
            c.get("id") != h.get("id")
            and c.get("stage") in ("Complete", "Archive pending", "Interrupted")
            and not qualified(c)
        ):
            event = health([c])
            events.append(
                {"id": event["alert"] + "/" + event["state"], "kind": "incident"}
            )
        receipt = c.get("repair") or {}
        if receipt:
            events.append({"id": c["id"] + "/" + receipt["phase"], "kind": "repair"})
        if (
            request_mismatch(c)
            or c.get("partial_search")
            or c.get("interaction_verified") is False
        ):
            continue
        if not receipt and c.get("id") != h.get("id") and c.get("id") != h.get("alert"):
            continue
        if (
            not (
                c.get("verdict") == "solved"
                and c.get("archived")
                and c.get("stage") == "Complete"
            )
            or len(c["cards"]) != 1
        ):
            continue
        card = c["cards"][0]
        if (
            not card.get("old")
            or card["old"] == card["new"]
            or card.get("migration") is not False
            or card["status"] != "guilty"
        ):
            continue
        for a in c.get("validated_alternatives", []):
            if (a["slug"], a["from"], a["to"]) == (
                card["slug"],
                card["new"],
                card["old"],
            ) and len(a["trials"]) == 2:
                rows.append(
                    {
                        "case": c["id"],
                        "slug": a["slug"],
                        "from": a["from"],
                        "to": a["to"],
                        "phase": receipt.get("phase"),
                        "trials": a["trials"],
                    }
                )
    return {"state": h["state"], "time": h.get("time"), "cases": rows, "events": events}


TOPICS = {
    "memory": r"\b(remember|recall|last repair|last incident|fixed last|last time)\b",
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
    cases = [
        other
        for other in cases
        if other.get("scenario_origin") == case.get("scenario_origin")
        and not other.get("synthetic")
        and not other.get("published_reproduction")
    ]
    if (
        topic in ("orders", "repair", "evidence", "why")
        and previous
        and previous[-1].get("topic") in ("memory", "history")
    ):
        prior = previous[-1].get("references", [])
        if prior and re.search(
            r"\b(that|it|then|those|there|previous|orders)\b", text, re.IGNORECASE
        ):
            case = next((other for other in cases if other["id"] == prior[0]), case)
    cards = case.get("cards", [])
    repair = case.get("repair", {})
    references = []
    if topic == "memory":
        records = [
            other
            for other in cases
            if other.get("archived")
            and other.get("stage") == "Complete"
            and other.get("validated_alternatives")
            and other.get("verdict") == "solved"
        ]
        if re.search(r"repair|fixed", text, re.IGNORECASE):
            records = [
                o
                for o in records
                if o.get("repair", {}).get("phase")
                in (
                    "verified",
                    "restored checkout passed",
                    "original files restored checkout unresolved",
                )
            ]
        references = [item["id"] for item in records[:3]]
        answer = (
            " ".join(
                f"{item['started'][:10]} · {item['detail']} "
                + (
                    "Store journal · " + item["repair"]["phase"] + "."
                    if item.get("repair")
                    else "Lab finding only."
                )
                for item in records[:3]
            )
            or "No matching verified incident in this store’s history."
        )
    elif topic == "history":
        slugs = {c["slug"] for c in cards}
        prior = [
            other
            for other in cases
            if other["id"] < case["id"]
            and other.get("stage") == "Complete"
            and other.get("archived")
            and other.get("validated_alternatives")
            and (
                not slugs
                or any(a["slug"] in slugs for a in other["validated_alternatives"])
            )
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
        if (
            repair.get("database_unchanged") is True
            and repair.get("preserved_orders") is not None
        ):
            answer += (
                f" The order checks matched for {repair['preserved_orders']} orders."
            )
        if repair.get("database_unchanged") is False:
            answer = "The database changed. I cannot confirm order preservation. Review the journal."
        references = [case["id"]]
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
        if references:
            follow = next((o for o in cases if o["id"] == references[0]), None)
            if follow and qualified(follow):
                answer += " The fresh checkout passed twice."
            elif follow:
                answer += " The follow-up did not qualify as a passing checkout."
            else:
                answer += " The follow-up report is unavailable."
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
                (
                    f"{c['slug']} · files changed at version {c['new']}"
                    if c.get("change") == "content"
                    else f"{c['slug']} · {c['old'] or 'added'} → {c['new']}"
                )
                for c in cards
            )
            or "No plugin versions changed in this comparison."
        )
    elif topic == "health":
        h = status or health(cases)
        answer = (
            h["state"] + ". Last verified checkout · " + (h["last_pass"] or "none yet")
        )
        references = [h["id"]]
        observed = next((x for x in cases if x["id"] == h["id"]), None)
        if observed and observed.get("detail"):
            answer += ". " + observed["detail"]
        if h["state"] == "Check overdue":
            answer += " The latest verified check is over 24 hours old."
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
