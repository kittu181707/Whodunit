"""What the owner named must be tested, explained or called out. Never swapped silently."""

import io
import json
import unittest
import zipfile
from unittest.mock import Mock

from test_dynamic_checkout import baseline, passed, snapshot

from detective import investigate
from engine import validate_result
from snapshots import bundle

TOLD = {"coupon": True, "product": True}


def run(play, source="owner", wanted=None):
    case = {"source": source, "complaint": "Coupon ocean.25 fails", "runs": []}
    planner = Mock(events=[])
    planner.name = "test"
    planner.read.return_value = (
        {"about": "coupon", "coupon": "ocean.25"}
        | {"product": "Glass & steel"}
        | (wanted or {})
    )
    planner.rank.side_effect = lambda cards, step: list(cards)
    investigate(case, snapshot("1"), snapshot("2"), planner, set(), play, lambda: None)
    return case


class Named(unittest.TestCase):
    def test_store_data_can_answer_without_a_browser(self):
        answer = {
            "outcome": "explained",
            "step": "Select product",
            "steps": [],
            "reason": "Coupon OLD20 expired on 20 December 2026.",
            "conclusive": True,
        }
        play = Mock(return_value=validate_result(answer, None))
        case = run(play)
        play.assert_called_once()
        self.assertEqual(case["verdict"], "explained")
        self.assertIn("expired on 20 December", case["detail"])
        self.assertTrue(all(c["status"] == "unproven" for c in case["cards"]))
        unsure = validate_result(answer | {"conclusive": False}, None)
        self.assertEqual(run(Mock(return_value=unsure))["verdict"], "inconclusive")

    def test_malformed_explanations_are_rejected(self):
        good = {
            "outcome": "explained",
            "step": "Select product",
            "steps": [],
            "reason": "x",
            "conclusive": True,
        }
        for bad in (
            {"reason": ""},
            {"reason": "x" * 401},
            {"reason": None},
            {"conclusive": 1},
            {"steps": ["Add to cart"]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_result(good | bad, None)
        with self.assertRaises(ValueError):
            validate_result(good, baseline())
        for named in (True, {"coupon": True}, TOLD | {"product": "yes"}):
            with self.subTest(named=named), self.assertRaises(ValueError):
                validate_result(passed(baseline()) | {"named": named}, None)

    def test_events_say_what_was_tested(self):
        def reply(named):
            return Mock(return_value=passed(baseline()) | {"named": named})

        events = " ".join(run(reply(TOLD))["events"])
        self.assertIn("Testing what you named: ocean.25 on Glass & steel.", events)
        events = " ".join(run(reply({"coupon": False, "product": False}))["events"])
        self.assertIn("No coupon matched “ocean.25”", events)
        self.assertIn("Tested Glass & steel with ocean.25 instead", events)

    def test_only_the_first_checkout_carries_the_request(self):
        wanted = {"text": "a", "about": "coupon", "coupon": None, "product": None}
        for control, expected in ((None, True), (baseline(), False)):
            data = bundle(
                snapshot("2"), snapshot("1"), [], "coupon", control, wanted=wanted
            )
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual(
                    "wanted" in json.loads(z.read("config.json")), expected
                )

    def test_imported_scenarios_have_renamed_coupons(self):
        play = Mock(return_value=passed(baseline()))
        self.assertIn("wanted", run(play))
        self.assertNotIn("wanted", run(play, source="scenario"))


if __name__ == "__main__":
    unittest.main()
