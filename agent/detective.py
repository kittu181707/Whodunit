"""Bounded, repeated checkout experiments. Only direct observations qualify a remedy."""

from agent.clues import collect, lead
from agent.scope import preflight
from agent.snapshots import compatible, diff, request_mismatch, unsupported_changes
from lab.measure import NO_PRODUCT

MAX_ATTEMPTS = 36


def investigate(
    case,
    good,
    current,
    planner,
    history,
    play,
    save,
    *,
    budget=12,
    php_log=lambda number: "",
):
    if type(budget) is not int or not 2 <= budget <= MAX_ATTEMPTS:
        raise ValueError(f"Use a budget of 2 to {MAX_ATTEMPTS} attempts")
    case["budget"] = budget
    patrol = case["source"] == "nightly"
    first_check = good is None
    recheck = good is current
    manual = case["source"] == "backup"
    reason = preflight(case["complaint"]) if not (patrol or manual) else None
    connected = "workspace" in case
    # A connected shop keeps its own theme and platform in every attempt. Those
    # changes limit the conclusion but do not stop plugin experiments.
    changes = [] if reason or connected else unsupported_changes(good, current)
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
    # With nothing to undo, "Control" and "Latest" would run the same cart
    # against exactly the same files and database. Only Latest can qualify
    # the new backup, so run its two independent checks just once.
    direct = not cards
    for i, c in enumerate(cards, 1):
        c["id"] = f"P{i}"
        c["prior"] = c["slug"] in history
    # Scheduled checks have no complaint. Imported scenarios rename every coupon.
    report = None
    if not (patrol or manual):
        report = planner.read(case["complaint"])
    if report and not case.get("scenario_origin"):
        case["wanted"] = {"text": case["complaint"], **report}
    case.update(
        cards=cards,
        direct=direct,
        good=None if first_check else good.name,
        verified_by=getattr(good, "verified_by", None),
        manifest_sha256=getattr(current, "digest", None),
        current=current.name,
        backups=[None if first_check else good.folder, current.folder],
        kind=report["about"] if report else "checkout",
        events=planner.events,
        model=planner.name,
    )
    if first_check:
        case["events"].append(
            "Only things Whodunit cannot undo have changed, so the shop was tested as it is now."
            if case.get("context")
            else "No verified backup yet. Checking the latest backup twice before using it as a reference."
        )
    elif case["verified_by"]:
        case["events"].append(
            f"Selected {good.name} because it passed checkout twice in check {good.verified_by}."
        )
    if direct and not first_check and not recheck:
        case["events"].append(
            "No plugin changes to undo. Checking the latest copy without a duplicate control."
        )
    if case.get("context"):
        case["events"].append(
            "Also changed since the last working copy: "
            + ", ".join(case["context"])
            + ". Every attempt used the current ones."
        )
    save()

    def note_request(named):
        """Say what was tested when the owner named something."""
        wanted = case.get("wanted")
        if not wanted or named is None:
            return
        choice = case["baseline"]["selection"]
        if named["coupon"] or named["product"]:
            tested = [choice["coupon"]] if named["coupon"] else []
            tested += [choice["name"]] if named["product"] else []
            case["events"].append(
                "Testing what you named: " + " on ".join(tested) + "."
            )

    def unmatched(reason):
        case["events"].append(reason)
        return finish("inconclusive", reason)

    def repeat(label, swap, *, screening=False, second=False):
        """Two matching runs. A screen is one run, which a second one can complete."""
        attempts = [2] if second else [1] if screening else [1, 2]
        if len(case["runs"]) + len(attempts) > budget:
            return "exhausted", None
        results = []
        for attempt in attempts:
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
            case["stage"] = f"Testing {label} · {attempt} of {attempts[-1]}"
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
            if r["outcome"] in ("unavailable", "explained"):
                save()
                return r["outcome"], r
            if r["outcome"] in ("pass", "fail"):
                reason = request_mismatch(case)
                first = case["runs"][0].get("selection")
                if reason:
                    return "mismatch", reason
                if first and "selection" in r and r["selection"] != first:
                    return (
                        "mismatch",
                        "The selected cart changed between attempts. No cause can be established.",
                    )
            if r["outcome"] == "pass" and "baseline" not in case:
                case["baseline"] = {"selection": r["selection"], "totals": r["totals"]}
                note_request(r.get("named"))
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
        if case.get("context") and verdict == "inconclusive":
            detail += " Also changed: " + ", ".join(case["context"]) + "."
        for card in cards:
            if card["status"] in ("pending", "testing", "implicated") or (
                card["status"] == "cleared" and verdict != "solved"
            ):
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

    def explain(answer):
        """The store's own data answers the complaint. No plugin experiment is needed."""
        if answer["conclusive"]:
            return finish(
                "explained",
                answer["reason"] + " No browser checkout was attempted.",
            )
        return finish("inconclusive", answer["reason"] + " No checkout was attempted.")

    if direct:
        result, observed = repeat("Latest", [])
        if result == "mismatch":
            return unmatched(observed)
        if result == "explained":
            return explain(observed)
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
                " This is the new verified reference."
                if case.get("context")
                else " It can serve as the first verified reference."
                if first_check
                else " This verifies the previous result."
                if recheck
                else " No plugin changes were found."
            ),
        )
    # Both plugin sets must see the latest orders, products and coupon rules.
    baseline, control_step = repeat("Control", [card["slug"] for card in cards])
    facts["control"] = baseline
    if baseline == "mismatch":
        return unmatched(control_step)
    if baseline == "explained":
        return explain(control_step)
    if baseline == "unavailable":
        return finish("inconclusive", NO_PRODUCT + " No checkout was attempted.")
    if baseline == "unstable":
        return finish(
            "inconclusive",
            "The control did not repeat reliably. No update can be named.",
        )
    # Check the shop as it is now even when undoing every change did not help.
    latest, at = repeat("Latest", [])
    facts["latest"] = latest
    if latest == "mismatch":
        return unmatched(at)
    if baseline == "fail":
        if latest == "pass":
            return finish(
                "could not reproduce",
                "The shop as it is now passed checkout twice. "
                "The earlier plugin versions failed with today's data, so there is no comparison.",
            )
        if latest != "fail":
            return finish(
                "inconclusive",
                "The control checkout failed and the latest one did not repeat reliably.",
            )
        case["opened"] = True
        if control_step != at:
            return finish(
                "inconclusive",
                f"The control failed at “{control_step}” and the latest checkout failed at “{at}”. These failures are not comparable.",
            )
        return finish(
            "inconclusive",
            f"Both configurations failed at “{at}”. "
            + (
                "Undoing every plugin change did not fix it."
                if cards
                else "No plugin changes were found."
            )
            + " Without a passing control, I cannot isolate the cause.",
        )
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
    if not (connected or compatible(good, current)) or not cards:
        return finish(
            "inconclusive",
            "There is no supported plugin comparison for these backups.",
        )
    failed = [r["n"] for r in case["runs"] if r["config"] == "Latest"]
    collect(cards, good, current, at, "\n".join(php_log(n) for n in failed))
    case["stage"] = "Ranking the suspects"
    save()
    order = planner.rank(cards, at)
    for place, card in enumerate(order, 1):
        card["rank"] = place
    case["model"] = planner.name
    save()

    def undo(card):
        return ("Remove " if card["old"] is None else "Revert ") + card["id"]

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

    def everyone_except(card):
        return [c["slug"] for c in cards if c is not card]

    changed = "The result changed across attempts or failed at a different step."
    hits = []
    if len(cards) > 4:
        case["partial_search"] = True
        crashed = lead(cards)
        room = budget - len(case["runs"]) - 2
        if crashed and room >= (len(cards) - 1).bit_length() + 3:
            # A fatal error in the log names one plugin. Test it before splitting.
            crashed["status"] = "testing"
            outcome, stage = repeat(undo(crashed), [crashed["slug"]])
            if outcome == "pass":
                crashed["status"] = "implicated"
                hits = [crashed]
            elif outcome == "fail" and stage == at:
                crashed["status"] = "cleared"
            else:
                return finish("inconclusive", changed)
        if not hits:
            case["events"].append(
                "Group tests route the search. Only repeated individual trials can validate a remedy."
            )
            pool = narrow([c for c in order if c["status"] != "cleared"])
            if not pool:
                return finish(
                    "inconclusive",
                    "Group tests disagreed, failed at another step or ran out of attempts.",
                )
            order = pool
    queue = [] if hits else list(order)
    while queue:
        if len(case["runs"]) + 2 > budget:
            return finish(
                "inconclusive", "The experiment budget ended before confirmation."
            )
        card = queue.pop(0)
        card["status"] = "testing"
        outcome, stage = repeat(undo(card), [card["slug"]])
        if outcome not in ("pass", "fail") or (outcome == "fail" and stage != at):
            card["status"] = "unproven"
            return finish("inconclusive", changed)
        card["status"] = "implicated" if outcome == "pass" else "cleared"
        save()
        if outcome != "pass":
            continue
        hits.append(card)
        if len(cards) > 4:
            break
        if len(hits) > 1:
            continue
        # One remedy works. Check whether this change breaks checkout by itself, but
        # only when that cannot cost a result the individual tests would have found.
        left, used = len(queue), len(case["runs"])
        one_by_one, shortcut = used + 2 * left + 2, used + left + 5
        if left < 2 or not (
            shortcut <= budget or (one_by_one > budget and shortcut - 2 <= budget)
        ):
            continue
        outcome, stage = repeat("Keep only " + card["id"], everyone_except(card))
        if outcome == "fail" and stage == at:
            for other in queue:
                other["status"] = "cleared"
            break
        if outcome != "pass":
            return finish("inconclusive", changed)
        # It needs a partner. Screen the rest once and confirm the first that passes.
        for other in queue:
            other["status"] = "testing"
            outcome, stage = repeat(undo(other), [other["slug"]], screening=True)
            if outcome == "pass":
                outcome, stage = repeat(undo(other), [other["slug"]], second=True)
                if outcome != "pass":
                    return finish("inconclusive", changed)
                other["status"] = "implicated"
                hits.append(other)
                break
            if outcome != "fail" or stage != at:
                return finish("inconclusive", changed)
            other["status"] = "cleared"
            save()
        if len(hits) == 1:
            return finish(
                "inconclusive", "No second individual remedy explained the results."
            )
        break
    if len(cards) > 4 and len(hits) == 1:
        # Look for a second working alternative outside the first candidate.
        # Never describe a bounded search as proof of a unique cause.
        others = [c for c in cards if c not in hits]
        available = budget - len(case["runs"])
        deep = available >= 2 * ((len(others) - 1).bit_length() + 3)
        if deep or (lead(cards) in hits and available >= 2):
            result, step = repeat(
                "Keep only " + hits[0]["id"], everyone_except(hits[0])
            )
            if result == "pass":
                case["interaction_verified"] = False
                # Reserve room to test the proposed pair as well.
                if budget - len(case["runs"]) >= 2 * (
                    (len(others) - 1).bit_length() + 2
                ):
                    pool = narrow([c for c in others if c["status"] != "cleared"])
                    if not pool:
                        return finish(
                            "inconclusive", "The follow-up search was unstable."
                        )
                    for other in pool:
                        result, step = repeat(undo(other), [other["slug"]])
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
                for other in others:
                    other["status"] = "cleared"
    if len(hits) not in (1, 2):
        for c in cards:
            c["status"] = "unproven"
        return finish(
            "inconclusive", "Single reversions did not isolate one update or one pair."
        )
    if len(hits) == 2:
        combined = {c["slug"] for c in hits}
        untested = [c for c in cards if c["status"] == "pending"]
        if len(cards) <= 4 and untested:
            # The shortcut skipped someone. Show that these two are enough on their own.
            pair = "Keep only " + ", ".join(c["id"] for c in hits)
            result, step = repeat(pair, [c["slug"] for c in cards if c not in hits])
            if result == "exhausted":
                case["interaction_verified"] = False
            elif result == "fail" and step == at:
                case["interaction_verified"] = True
                for other in untested:
                    other["status"] = "cleared"
            else:
                return finish(
                    "inconclusive",
                    "Undoing either of two changes helps, but another change is involved too.",
                )
        elif len(cards) == 2:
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
    if len(hits) == 1 and case.get("partial_search"):
        explanation += " Other contributors were not excluded."
    elif len(hits) == 1 and any(
        r["config"].startswith("Keep only") for r in case["runs"]
    ):
        explanation += " Checkout also failed twice with this change alone."
    if len(hits) == 2:
        explanation += (
            (
                " Checkout also failed twice with only these two changes."
                if any(
                    r["config"] == "Keep only " + ", ".join(c["id"] for c in hits)
                    for r in case["runs"]
                )
                else " Checkout also passed after undoing both changes together."
            )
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
