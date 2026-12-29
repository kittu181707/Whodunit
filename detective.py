"""Bounded, repeatable leave-one-update-out experiments with a single verifier."""

from snapshots import compatible, diff


def investigate(case, good, current, planner, history, play, save):
    patrol = case["source"] == "nightly"
    cards = diff(good, current)
    for i, c in enumerate(cards, 1):
        c["id"] = f"P{i}"
        c["prior"] = c["slug"] in history
    case.update(
        cards=cards,
        good=good.name,
        current=current.name,
        backups=[good.folder, current.folder],
        kind="checkout" if patrol else planner.classify(case["complaint"]),
        events=planner.events,
        model=planner.name,
    )
    save()

    def repeat(snap, label, card=None):
        results = []
        for attempt in [1, 2]:
            if len(case["runs"]) >= 12:
                raise RuntimeError("Experiment budget reached")
            number = len(case["runs"]) + 1
            row = {
                "n": number,
                "config": label,
                "attempt": attempt,
                "outcome": "running",
                "backup": snap.name,
            }
            case["runs"].append(row)
            case["stage"] = f"Testing {label} · {attempt} of 2"
            save()
            r = play(snap, good, [card["slug"]] if card else [], case["kind"], number)
            row.update(r)
            results.append((r["outcome"], r["step"]))
            save()
        if results[0] != results[1] or results[0][0] not in ("pass", "fail"):
            return "unstable", None
        return results[0]

    facts = {}

    def finish(verdict, detail):
        case.update(verdict=verdict, detail=detail, stage="Writing report")
        facts.update(verdict=verdict, checkouts=len(case["runs"]))
        if verdict == "solved":
            facts["implicated_ids"] = [
                c["id"] for c in cards if c["status"] == "guilty"
            ]
        if verdict != "healthy":
            case["note"] = planner.report(facts)
        case["model"] = (
            planner.name
            if planner.name != "Scripted verifier" or not patrol
            else "Scheduled verifier"
        )
        save()

    if patrol:
        latest, at = repeat(current, "Latest")
        facts["latest"] = latest
        if latest == "pass":
            return finish(
                "healthy", "Both scheduled orders passed. No case was opened."
            )
        if latest != "fail":
            return finish(
                "inconclusive", "Patrol results disagreed. No case was opened."
            )
        case["opened"] = True
    baseline, _ = repeat(good, "Control")
    facts["control"] = baseline
    if not patrol:
        latest, at = repeat(current, "Latest")
        facts["latest"] = latest
    if "unstable" in (baseline, latest):
        return finish(
            "inconclusive",
            "Repeated results disagreed or the browser was unavailable. No update can be named.",
        )
    if baseline != "pass" or latest != "fail":
        for c in cards:
            c["status"] = "unproven"
        return finish(
            "could not reproduce",
            "All four lab orders went through with SAVE10 at $10.80. No update was implicated."
            if baseline == latest == "pass"
            else "Checkout failed on the control too. The updated plugins have no isolated effect yet.",
        )
    if not compatible(good, current) or not 1 <= len(cards) <= 4:
        return finish(
            "inconclusive",
            "The backups differ beyond supported version changes, or the comparison exceeds 12 checkouts.",
        )
    remaining = {c["id"]: c for c in cards}
    observations = {}
    while remaining:
        previous = [k for k, c in remaining.items() if c["prior"]]
        key = planner.choose(list(remaining), observations, previous)
        if key not in remaining:
            return finish("inconclusive", "The planner returned an unsupported action.")
        card = remaining.pop(key)
        card["status"] = "testing"
        case["model"] = planner.name
        outcome, stage = repeat(current, "Revert " + key, card)
        if outcome == "unstable" or (outcome == "fail" and stage != at):
            card["status"] = "unproven"
            return finish(
                "inconclusive",
                "The result changed across attempts or failed at a different step.",
            )
        observations[key] = outcome
        card["status"] = "implicated" if outcome == "pass" else "cleared"
        save()
    hits = [c for c in cards if c["status"] == "implicated"]
    if len(hits) not in (1, 2):
        for c in cards:
            c["status"] = "unproven"
        return finish(
            "inconclusive", "Single reversions did not isolate one update or one pair."
        )
    for c in hits:
        c["status"] = "guilty"
    versions = ", ".join(f"{c['slug']} {c['old']} → {c['new']}" for c in hits)
    explanation = (
        "Reverting either update alone restored checkout twice with the latest data."
        if len(hits) == 2
        else "Reverting this update restored checkout twice with the latest data."
    )
    return finish(
        "solved",
        versions
        + ". "
        + explanation
        + " Keep the current database. Review compatibility with the plugin maintainer before changing the store.",
    )
