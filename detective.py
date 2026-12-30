"""Bounded, repeatable leave-one-update-out experiments with a single verifier."""

from lab.measure import NO_PRODUCT
from snapshots import compatible, diff


def investigate(case, good, current, planner, history, play, save):
    patrol = case["source"] == "nightly"
    first_check = good is None
    recheck = good is current
    direct = first_check or recheck
    manual = case["source"] == "backup"
    cards = [] if first_check else diff(good, current)
    for i, c in enumerate(cards, 1):
        c["id"] = f"P{i}"
        c["prior"] = c["slug"] in history
    case.update(
        cards=cards,
        direct=direct,
        good=None if first_check else good.name,
        verified_by=getattr(good, "verified_by", None),
        manifest_sha256=getattr(current, "digest", None),
        current=current.name,
        backups=[None if first_check else good.folder, current.folder],
        kind="checkout" if patrol or manual else planner.classify(case["complaint"]),
        events=planner.events,
        model=planner.name,
    )
    if first_check:
        case["events"].append(
            "No verified backup yet. Checking the latest backup twice before using it as a reference."
        )
    elif case["verified_by"]:
        case["events"].append(
            f"Selected {good.name} because it passed checkout twice in check {good.verified_by}."
        )
    save()

    def repeat(label, swap):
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
                "backup": current.name,
                "reverted": list(swap),
            }
            case["runs"].append(row)
            case["stage"] = f"Testing {label} · {attempt} of 2"
            save()
            r = play(
                current,
                good or current,
                list(swap),
                case["kind"],
                number,
                case.get("baseline"),
            )
            row.update(r)
            if r["outcome"] == "unavailable":
                save()
                return "unavailable", None
            if (
                (label == "Control" or direct)
                and attempt == 1
                and r["outcome"] == "pass"
            ):
                case["baseline"] = {"selection": r["selection"], "totals": r["totals"]}
                if not r["selection"]["coupon"]:
                    case["kind"] = "checkout"
                    case["events"].append(
                        "No applicable coupon was found. Only checkout was tested."
                    )
            results.append((r["outcome"], r["step"]))
            save()
        if results[0] != results[1] or results[0][0] not in ("pass", "fail"):
            return "unstable", None
        return results[0]

    facts = {}

    def finish(verdict, detail):
        for card in cards:
            if card["status"] in ("pending", "testing"):
                card["status"] = "unproven"
        case.update(verdict=verdict, detail=detail, stage="Writing report")
        facts.update(verdict=verdict, checkouts=len(case["runs"]))
        if verdict == "solved":
            facts["implicated_ids"] = [
                c["id"] for c in cards if c["status"] == "guilty"
            ]
        if not first_check and facts.get("latest") == "fail":
            case["note"] = planner.report(facts)
        case["model"] = (
            "Browser verifier"
            if (manual or patrol) and planner.name == "Scripted verifier"
            else planner.name
        )
        save()

    if direct:
        result, _ = repeat("Latest", [])
        if result == "unavailable":
            return finish("inconclusive", NO_PRODUCT + " No checkout was attempted.")
        if result != "pass":
            if patrol and result == "fail":
                case["opened"] = True
            return finish(
                "inconclusive",
                "Checkout did not pass twice. There is no independent comparison. No plugin was implicated.",
            )
        total = case["baseline"]["totals"]["total"]
        return finish(
            "healthy" if patrol or manual else "could not reproduce",
            f"The latest backup passed checkout twice at {total}."
            + (
                " It can serve as the first verified reference."
                if first_check
                else " This verifies the previous result."
            ),
        )
    # Both plugin sets must see the latest orders, products and coupon rules.
    baseline, _ = repeat("Control", [card["slug"] for card in cards])
    facts["control"] = baseline
    if baseline == "unavailable":
        return finish("inconclusive", NO_PRODUCT + " No checkout was attempted.")
    if baseline == "unstable":
        return finish(
            "inconclusive",
            "The control did not repeat reliably. No update can be named.",
        )
    if baseline != "pass":
        return finish(
            "could not reproduce",
            "The control checkout failed. There is no reliable comparison for the updates.",
        )
    latest, at = repeat("Latest", [])
    facts["latest"] = latest
    if latest == "unstable":
        return finish(
            "inconclusive",
            "Repeated results disagreed or the browser was unavailable. No update can be named.",
        )
    if latest == "pass":
        choice = case["baseline"]["selection"]
        total = case["baseline"]["totals"]["total"]
        detail = f"Both latest orders matched the control at {total}."
        if not choice["coupon"]:
            detail += " No applicable coupon was available. Only checkout was tested."
        return finish(
            "healthy" if patrol or manual else "could not reproduce",
            detail
            + (" No case was opened." if patrol else " No update was implicated."),
        )
    if latest != "fail":
        return finish("inconclusive", "The latest checkout could not be verified.")
    if patrol:
        case["opened"] = True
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
        outcome, stage = repeat("Revert " + key, [card["slug"]])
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
