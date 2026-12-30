"""Bounded, repeated checkout experiments. Only direct observations qualify a remedy."""

from lab.measure import NO_PRODUCT
from scope import preflight
from snapshots import compatible, diff, unsupported_changes


MAX_ATTEMPTS = 36


def investigate(case, good, current, planner, history, play, save, *, budget=12):
    if type(budget) is not int or not 2 <= budget <= MAX_ATTEMPTS:
        raise ValueError(f"Use a budget of 2 to {MAX_ATTEMPTS} attempts")
    case["budget"] = budget
    patrol = case["source"] == "nightly"
    first_check = good is None
    recheck = good is current
    direct = first_check or recheck
    manual = case["source"] == "backup"
    reason = preflight(case["complaint"]) if not (patrol or manual) else None
    changes = [] if reason else unsupported_changes(good, current)
    if reason or changes:
        case.update(
            verdict="unsupported",
            stage="Outside scope",
            cards=[],
            events=[],
            model="No model used",
            detail=reason
            or (
                "I cannot investigate these changes: "
                + ", ".join(changes)
                + ". No checkout ran."
            ),
            unsupported=changes,
            opened=True,
        )
        save()
        return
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

    def repeat(label, swap, *, screening=False):
        repetitions = 1 if screening else 2
        if len(case["runs"]) + repetitions > budget:
            return "exhausted", None
        results = []
        for attempt in range(1, repetitions + 1):
            if len(case["runs"]) >= budget:
                raise RuntimeError("Experiment budget reached")
            number = len(case["runs"]) + 1
            row = {
                "n": number,
                "config": label,
                "attempt": attempt,
                "outcome": "running",
                "backup": current.name,
                "reverted": list(swap),
                "screening": screening,
            }
            case["runs"].append(row)
            case["stage"] = f"Testing {label} · {attempt} of {repetitions}"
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
        if results[0] != results[-1] or results[0][0] not in ("pass", "fail"):
            return "unstable", None
        return results[0]

    facts = {}

    def finish(verdict, detail):
        for card in cards:
            if card["status"] in ("pending", "testing", "implicated"):
                card["status"] = "unproven"
        case.update(verdict=verdict, detail=detail, stage="Writing report")
        facts.update(verdict=verdict, checkouts=len(case["runs"]))
        if verdict == "solved":
            facts["implicated_ids"] = [
                c["id"] for c in cards if c["status"] == "guilty"
            ]
        if not first_check and facts.get("latest") == "fail":
            facts["passed"] = sum(r["outcome"] == "pass" for r in case["runs"])
            facts["failed"] = sum(r["outcome"] == "fail" for r in case["runs"])
            case["note"] = planner.report(facts)
            case["note_source"] = "verifier"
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
    if latest == "exhausted":
        return finish("inconclusive", "No budget left to repeat the latest checkout.")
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
    previous = case.get("previous_incident")
    if (
        patrol
        and previous
        and previous["step"] == at
        and previous["baseline"] == case.get("baseline")
    ):
        case.update(repeat_of=previous["id"], incident=previous["key"], opened=False)
        return finish(
            "inconclusive",
            "The same checkout failure repeated on an unchanged snapshot. See the open incident. No new cause was assigned.",
        )
    if not compatible(good, current) or not cards:
        return finish(
            "inconclusive",
            "There is no supported plugin comparison for these backups.",
        )
    remaining = {c["id"]: c for c in cards}
    observations = {}

    def narrow(pool):
        # Spend single observations only on routing when paired splits cannot
        # fit. Control, latest and every individual remedy always repeat.
        while len(pool) > 2:
            split = (len(pool) + 1) // 2
            group = pool[:split]
            pairs = (len(pool) - 1).bit_length() + 1
            available = budget - len(case["runs"])
            # Do not weaken routing evidence if even single screens cannot
            # fund both candidates at the last fork.
            probe = pairs + 2 <= available < 2 * pairs
            outcome, stage = repeat(
                ("Screen group " if probe else "Undo group ")
                + ", ".join(c["id"] for c in group),
                [c["slug"] for c in group],
                screening=probe,
            )
            if outcome == "pass":
                pool = group
            elif outcome == "fail" and stage == at:
                pool = pool[split:]
            else:
                return []
        return pool

    if len(cards) > 4:
        pool = sorted(cards, key=lambda card: not card["prior"])
        case["events"].append(
            "Group tests route the search. Only repeated individual trials can validate a remedy."
        )
        pool = narrow(pool)
        if not pool:
            return finish(
                "inconclusive",
                "Group tests disagreed, failed at another step or ran out of attempts.",
            )
        remaining = {c["id"]: c for c in pool}
    while remaining:
        if len(case["runs"]) + 2 > budget:
            return finish(
                "inconclusive", "The experiment budget ended before confirmation."
            )
        previous = [k for k, c in remaining.items() if c["prior"]]
        key = planner.choose(list(remaining), observations, previous)
        if key not in remaining:
            return finish("inconclusive", "The planner returned an unsupported action.")
        card = remaining.pop(key)
        card["status"] = "testing"
        case["model"] = planner.name
        outcome, stage = repeat(
            ("Remove " if card["old"] is None else "Revert ") + key, [card["slug"]]
        )
        if outcome == "unstable" or (outcome == "fail" and stage != at):
            card["status"] = "unproven"
            return finish(
                "inconclusive",
                "The result changed across attempts or failed at a different step.",
            )
        observations[key] = outcome
        card["status"] = "implicated" if outcome == "pass" else "unproven"
        save()
        if len(cards) > 4 and outcome == "pass":
            break
    hits = [c for c in cards if c["status"] == "implicated"]
    if len(cards) > 4 and len(hits) == 1:
        # Look for a second working alternative outside the first candidate.
        # Never describe a bounded search as proof of a unique cause.
        case["partial_search"] = True
        others = [c for c in cards if c not in hits]
        if budget - len(case["runs"]) >= 2 * ((len(others) - 1).bit_length() + 3):
            result, step = repeat(
                "Keep only " + hits[0]["id"], [c["slug"] for c in others]
            )
            if result == "pass":
                case["interaction_verified"] = False
                # Reserve room to test the proposed pair as well.
                if budget - len(case["runs"]) >= 2 * (
                    (len(others) - 1).bit_length() + 2
                ):
                    pool = narrow(others)
                    if not pool:
                        return finish(
                            "inconclusive", "The follow-up search was unstable."
                        )
                    for other in pool:
                        key = other["id"]
                        result, step = repeat(
                            ("Remove " if other["old"] is None else "Revert ") + key,
                            [other["slug"]],
                        )
                        if result == "pass":
                            other["status"] = "implicated"
                            hits.append(other)
                            break
                        if result != "fail" or step != at:
                            return finish(
                                "inconclusive",
                                "The second remedy could not be checked reliably.",
                            )
                    if len(hits) == 1:
                        return finish(
                            "inconclusive",
                            "No second individual remedy explained the group results.",
                        )
            elif result != "fail" or step != at:
                return finish("inconclusive", "The complementary check did not repeat.")
            else:
                case["partial_search"] = False
    if len(hits) not in (1, 2):
        for c in cards:
            c["status"] = "unproven"
        return finish(
            "inconclusive", "Single reversions did not isolate one update or one pair."
        )
    if len(hits) == 2:
        combined = {c["slug"] for c in hits}
        if len(cards) == 2:
            # The control already undid both while keeping all other plugins fixed.
            case["interaction_verified"] = True
        elif len(case["runs"]) + 2 <= budget:
            result, _ = repeat("Undo both changes", sorted(combined))
            if result != "pass":
                return finish(
                    "inconclusive",
                    "The joint reversion did not reliably restore checkout.",
                )
            case["interaction_verified"] = True
        else:
            case["interaction_verified"] = False
            case["events"].append(
                "Two working alternatives were observed. The budget did not allow a separate interaction check."
            )
    case["validated_alternatives"] = []
    for c in hits:
        c["status"] = "guilty"
        case["validated_alternatives"].append(
            {
                "slug": c["slug"],
                "from": c["new"],
                "to": c["old"],
                "trials": [
                    r["n"]
                    for r in case["runs"]
                    if r["config"] != "Control"
                    and r["reverted"] == [c["slug"]]
                    and r["outcome"] == "pass"
                ],
            }
        )
    versions = ", ".join(
        f"{c['slug']} added at {c['new']}"
        if c["old"] is None
        else f"{c['slug']} files changed at {c['new']}"
        if c["change"] == "content"
        else f"{c['slug']} {c['old']} → {c['new']}"
        for c in hits
    )
    explanation = (
        "Undoing either change alone restored checkout twice with the latest data."
        if len(hits) == 2
        else "Undoing this change restored checkout twice with the latest data."
    )
    if len(cards) > 4 and len(hits) == 1:
        explanation += " Other contributors were not excluded."
    if len(hits) == 2:
        explanation += (
            " Checkout also passed after undoing both changes together."
            if case["interaction_verified"]
            else " A two-plugin interaction remains unconfirmed."
        )
    return finish(
        "solved",
        versions
        + ". "
        + explanation
        + " Keep the current database. Review compatibility with the plugin maintainer before changing the store.",
    )
