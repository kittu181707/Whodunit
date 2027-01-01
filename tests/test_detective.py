"""Synthetic outcomes to test the decision rules. No plugin implementation or live data."""

import itertools
import unittest
from types import SimpleNamespace

from agent.detective import investigate
from agent.planner import Planner


def snap(version, n):
    keys = [f"p{i}" for i in range(1, n + 1)]
    return SimpleNamespace(
        name=version,
        folder="0",
        m={
            "plugins": dict.fromkeys(keys, version),
            "active": keys,
            "theme": {"one": "2"},
            "wordpress": "7",
            "php": "8",
        },
    )


def evaluate(outcome, n=4, patrol=False, history=None, log=""):
    p = Planner.__new__(Planner)
    p.events = []
    p.name = "unit test"
    p.ask = lambda *args: None
    case = {
        "source": "nightly" if patrol else "owner",
        "complaint": "coupon error",
        "runs": [],
        "opened": not patrol,
    }
    good = snap("1", n)
    latest = snap("2", n)

    def run(s, g, swap, kind, num, baseline):
        # All configurations now use the latest snapshot. Only plugin files change.
        if s is not latest:
            raise AssertionError("Old database used")
        result = outcome(set(swap) != set(s.m["plugins"]), swap, num)
        return {
            "outcome": result,
            "selection": {"coupon": "winter"},
            "totals": {"total": "6,55 EUR"},
            "step": "Check total" if result == "fail" else "Place order",
        }

    investigate(
        case,
        good,
        latest,
        p,
        history or set(),
        run,
        lambda: None,
        php_log=lambda number: log,
    )
    return case


class VerdictTest(unittest.TestCase):
    def test_arbitrary_single_and_pair(self):
        for count in (3, 4):
            for size in (1, 2):
                for group in itertools.combinations(
                    [f"p{i}" for i in range(1, count + 1)], size
                ):
                    with self.subTest(group=group):
                        c = evaluate(
                            lambda latest, swap, num, g=group: (
                                "fail" if latest and set(g).isdisjoint(swap) else "pass"
                            ),
                            count,
                        )
                        self.assertEqual(c["verdict"], "solved")
                        self.assertEqual(
                            [a["slug"] for a in c["cards"] if a["status"] == "guilty"],
                            list(group),
                        )
                        self.assertLessEqual(len(c["runs"]), 12)
                        self.assertTrue(all(r["backup"] == "2" for r in c["runs"]))
                        for remedy in c["validated_alternatives"]:
                            self.assertEqual(len(remedy["trials"]), 2)
                        if size == 2 and count == 3:
                            self.assertTrue(c["interaction_verified"])
                        elif size == 2 and not c["interaction_verified"]:
                            self.assertIn("unconfirmed", c["detail"])

    def test_good_ranking_saves_checkouts(self):
        def blame(slug):
            return lambda latest, swap, num: (
                "fail" if latest and slug not in swap else "pass"
            )

        first = evaluate(blame("p1"))
        self.assertEqual(len(first["runs"]), 8)
        self.assertEqual(first["runs"][-1]["config"], "Keep only P1")
        self.assertEqual(
            [c["status"] for c in first["cards"]],
            ["guilty", "cleared", "cleared", "cleared"],
        )
        self.assertIn("with this change alone", first["detail"])
        self.assertEqual(len(evaluate(blame("p4"))["runs"]), 12)
        # The same culprit costs less once the evidence puts it first.
        self.assertEqual(len(evaluate(blame("p4"), history={"p4"})["runs"]), 8)

    def test_three_way_conflict_is_never_pinned_on_two(self):
        for count in (3, 4):
            for trio in itertools.combinations(
                [f"p{i}" for i in range(1, count + 1)], 3
            ):
                c = evaluate(
                    lambda latest, swap, num, g=trio: (
                        "fail" if latest and set(g).isdisjoint(swap) else "pass"
                    ),
                    count,
                )
                self.assertFalse(c.get("interaction_verified"), (trio, c["detail"]))

    def test_independent_pairs_are_inconclusive(self):
        for count in (2, 3, 4):
            for pair in itertools.combinations(
                [f"p{i}" for i in range(1, count + 1)], 2
            ):
                c = evaluate(
                    lambda latest, swap, num, g=pair: (
                        "fail" if latest and not set(g) <= set(swap) else "pass"
                    ),
                    count,
                )
                self.assertEqual(c["verdict"], "inconclusive")
                self.assertTrue(all(x["status"] == "unproven" for x in c["cards"]))

    def test_flaky(self):
        for n in [2, 4, 6, 8]:
            c = evaluate(
                lambda latest, swap, num, i=n: "fail" if latest and num != i else "pass"
            )
            self.assertEqual(c["verdict"], "inconclusive")

    def test_control_failed(self):
        case = evaluate(lambda *_: "fail")
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertEqual(
            [r["config"] for r in case["runs"]],
            ["Control", "Control", "Latest", "Latest"],
        )
        self.assertIn("Undoing every plugin change did not fix it", case["detail"])
        self.assertTrue(all(c["status"] == "unproven" for c in case["cards"]))
        self.assertTrue(evaluate(lambda *_: "fail", patrol=True)["opened"])

    def test_old_plugins_fail_but_the_shop_works(self):
        case = evaluate(lambda latest, *_: "pass" if latest else "fail")
        self.assertEqual(case["verdict"], "could not reproduce")
        self.assertIn("as it is now passed", case["detail"])
        self.assertIn("baseline", case)

    def test_healthy_patrol(self):
        case = evaluate(lambda *_: "pass", patrol=True)
        self.assertEqual(case["verdict"], "healthy")
        self.assertEqual(
            [r["config"] for r in case["runs"]],
            ["Control", "Control", "Latest", "Latest"],
        )
        self.assertFalse(case["opened"])

    def test_past_conviction(self):
        c = evaluate(
            lambda latest, swap, num: "fail" if latest and "p2" not in swap else "pass",
            patrol=True,
            history={"p3"},
        )
        self.assertTrue(c["opened"])
        self.assertEqual(c["runs"][4]["config"], "Revert P3")
        self.assertTrue(any("past conviction" in e for e in c["events"]))

    def test_no_valid_single_reversal(self):
        c = evaluate(lambda latest, *_: "fail" if latest else "pass")
        self.assertEqual(c["verdict"], "inconclusive")

    def test_too_many_changes(self):
        c = evaluate(lambda latest, *_: "fail" if latest else "pass", 5)
        self.assertLessEqual(len(c["runs"]), 12)
        self.assertEqual(c["verdict"], "inconclusive")

    def test_disallowed_model_action(self):
        p = Planner.__new__(Planner)
        p.events = []
        p.ask = lambda *_: "delete everything"
        cards = [{"id": "P1"}, {"id": "P2", "prior": True}]
        self.assertEqual([c["id"] for c in p.rank(cards, "Place order")], ["P2", "P1"])
        self.assertNotIn("delete", " ".join(p.events))
