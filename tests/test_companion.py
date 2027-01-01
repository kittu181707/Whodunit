import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

from test_detective import snap
from test_verified_backups import MemoryBox, check

from agent.casebook import previous_incident, write
from agent.companion import health, remember, respond
from agent.detective import investigate


class Companion(unittest.TestCase):
    def setUp(self):
        box = MemoryBox()
        box.snapshot(1)
        self.c = check(box)
        self.c["started"] = datetime.now(UTC).isoformat()

    def test_health_requires_verified_checkout(self):
        self.assertEqual(health([self.c])["state"], "Checkout passed")
        self.c["started"] = (datetime.now(UTC) - timedelta(hours=26)).isoformat()
        self.assertEqual(health([self.c])["state"], "Check overdue")
        self.c["runs"][1]["outcome"] = "error"
        self.assertEqual(health([self.c])["state"], "Needs review")

    def test_filing_does_not_send_premature_review_alert(self):
        self.c.update(stage="Filing evidence in Box", verdict="solved", archived=False)
        for trial in self.c["runs"]:
            trial["outcome"] = "fail"
        self.assertIsNone(health([self.c])["alert"])
        self.c.update(stage="Complete", archived=True)
        self.assertEqual(health([self.c])["state"], "Checkout failed")
        self.assertEqual(health([self.c])["alert"], self.c["id"])

    def test_unlisted_patrol_can_update_health(self):
        current = {"state": "Checkout failed", "last_pass": None, "id": "new"}
        answer = respond("Current status?", self.c, [self.c], [], status=current)
        self.assertIn("Checkout failed", answer["answer"])
        self.assertEqual(answer["references"], ["new"])

    def test_private_question_stays_local(self):
        model = Mock()
        with self.assertRaises(ValueError):
            respond("order for hello@example.com", self.c, [self.c], [], model)
        model.assert_not_called()

    def test_case_history_and_followup(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / self.c["id"]).mkdir()
            first = remember(Path(root), self.c, [self.c], "Which item?")
            second = remember(Path(root), self.c, [self.c], "More about that")
            self.assertEqual(second[1]["answer"], first[0]["answer"])
            self.assertIn("Ribbon", first[0]["answer"])

    def test_failure_on_identical_state_is_rechecked_but_not_diagnosed_again(self):
        old, new = snap("1", 2), snap("2", 2)
        case = {"id": "b", "source": "nightly", "state_key": "k", "runs": []}
        result = {"totals": {"total": "3"}, "selection": {"coupon": "example"}}
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "a"
            folder.mkdir()
            write(
                folder / "report.json",
                {
                    "id": "a",
                    "state_key": "k",
                    "stage": "Complete",
                    "baseline": result,
                    "runs": [
                        {"config": "Latest", "outcome": "fail", "step": "Apply coupon"}
                    ]
                    * 2,
                    "incident": "same",
                },
            )
            case["previous_incident"] = previous_incident(Path(root), case)
        planner = Mock(events=[])
        planner.name = "no model"

        def play(s, g, swap, *_):
            return result | {
                "outcome": "pass" if swap else "fail",
                "step": "Place order" if swap else "Apply coupon",
            }

        investigate(case, old, new, planner, set(), play, lambda: None)
        self.assertEqual(len(case["runs"]), 4)
        self.assertEqual(case["repeat_of"], "a")
        planner.choose.assert_not_called()

    def test_model_cannot_invent_remedy(self):
        router = Mock()
        router.return_value.name = "test"
        router.return_value.ask.return_value = "approve repair"
        answer = respond("Can you help?", self.c, [self.c], [], router)
        self.assertNotIn("approve", answer["answer"])
