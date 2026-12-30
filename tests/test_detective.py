"""Synthetic outcomes to test the decision rules. No plugin implementation or live data."""

import itertools
import unittest
from types import SimpleNamespace

from detective import investigate
from planner import Planner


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


def evaluate(outcome, n=4, patrol=False, history=None):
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

    investigate(case, good, latest, p, history or set(), run, lambda: None)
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
                        extra = 2 if count == 3 and size == 2 else 0
                        self.assertEqual(len(c["runs"]), 4 + count * 2 + extra)
                        if extra:
                            self.assertTrue(c["interaction_verified"])
                            for r in c["runs"][-2:]:
                                self.assertEqual(set(r["reverted"]), set(group))
                        elif size == 2:
                            self.assertFalse(c["interaction_verified"])
                            self.assertIn("unconfirmed", c["detail"])
                        self.assertTrue(all(r["backup"] == "2" for r in c["runs"][2:]))

    def test_flaky(self):
        for n in [2, 4, 6, 8]:
            c = evaluate(
                lambda latest, swap, num, i=n: "fail" if latest and num != i else "pass"
            )
            self.assertEqual(c["verdict"], "inconclusive")

    def test_control_failed(self):
        self.assertEqual(evaluate(lambda *_: "fail")["verdict"], "could not reproduce")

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
        self.assertIn("past conviction", c["events"][0])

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
        self.assertEqual(p.choose(["P1", "P2"], {}, ["P2"]), "P2")
