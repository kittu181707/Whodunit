"""What the owner named must be tested, explained or called out. Never swapped silently."""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from test_dynamic_checkout import baseline, passed, snapshot

from agent.detective import investigate
from agent.engine import validate_result
from agent.snapshots import bundle, checkout_record, request_mismatch
from store.repair import qualify

TOLD = {"coupon": True, "product": True}


def run(play, wanted=None, **extra):
    case = {"source": "owner", "complaint": "Coupon ocean.25 fails", "runs": []}
    case |= extra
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

    def test_different_item_cannot_support_a_repair_or_reference(self):
        for field, value in [("product", "Different item"), ("coupon", "DIFFERENT")]:
            play = Mock(return_value=passed(baseline()) | {"named": TOLD})
            case = run(play, wanted={field: value})
            self.assertEqual(case["verdict"], "inconclusive")
            play.assert_called_once()
            # Also check previously archived reports that claimed success.
            case.update(
                verdict="solved",
                stage="Complete",
                archived=True,
                manifest_sha256="digest",
            )
            self.assertTrue(request_mismatch(case))
            self.assertIsNone(checkout_record(case))
            with self.assertRaisesRegex(ValueError, "tested cart"):
                qualify(case, "one")

    def test_older_mismatched_report_cannot_offer_approval(self):
        from agent import server

        case = run(Mock(return_value=passed(baseline()) | {"named": TOLD}))
        case.update(
            id="20261230T130000Z-1234",
            stage="Complete",
            opened=True,
            archived=True,
            verdict="solved",
            validated_alternatives=[{"slug": "one"}],
        )
        case["wanted"]["product"] = "Another product"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(server, "DATA", Path(tmp)),
            patch.object(server, "READONLY", True),
        ):
            folder = Path(tmp) / case["id"]
            folder.mkdir()
            report = folder / "report.json"
            report.write_text(json.dumps(case))
            view = server.cases()["cases"][0]
            self.assertEqual(view["verdict"], "inconclusive")
            self.assertFalse(view["validated_alternatives"])
            self.assertEqual(json.loads(report.read_text())["verdict"], "solved")

    def test_failed_control_and_different_latest_never_clear_plugins(self):
        for changed in ("item", "step", "same"):

            def play(s, g, swap, kind, n, expected, changed=changed):
                cart = baseline()
                if n > 2 and changed == "item":
                    cart["selection"]["product"] += 1
                return {
                    "selection": cart["selection"],
                    "named": TOLD,
                    "outcome": "fail",
                    "step": "Place order"
                    if changed == "step" and n > 2
                    else "Add to cart",
                }

            case = run(play)
            self.assertEqual(case["verdict"], "inconclusive")
            self.assertTrue(all(c["status"] == "unproven" for c in case["cards"]))
            self.assertNotIn("validated_alternatives", case)
            self.assertIn(
                {
                    "item": "cart changed",
                    "step": "not comparable",
                    "same": "cannot isolate",
                }[changed],
                case["detail"],
            )

    def test_failed_control_pins_selection_without_setting_expected_amounts(self):
        cart = baseline()
        pin = {"selection": cart["selection"]}
        self.assertEqual(validate_result(passed(cart), pin), passed(cart))
        with self.assertRaisesRegex(ValueError, "selected cart"):
            validate_result(passed(baseline("another")), pin)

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
        for missing in ("product", "coupon"):
            play = reply(TOLD | {missing: False})
            case = run(play)
            self.assertEqual(case["verdict"], "inconclusive")
            self.assertIn(f"No {missing} matched", case["detail"])
            self.assertNotIn("validated_alternatives", case)
            play.assert_called_once()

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
        self.assertNotIn("wanted", run(play, scenario_origin="https://shop.example/"))


if __name__ == "__main__":
    unittest.main()
