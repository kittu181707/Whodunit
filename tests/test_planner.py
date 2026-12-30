"""Keep classification errors from suppressing receipt checks or overriding results."""

import unittest
from unittest.mock import Mock

from planner import Planner


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.planner = Planner.__new__(Planner)
        self.planner.events = []
        self.planner.ask = Mock()

    def test_order_only(self):
        self.planner.ask.return_value = "coupon"
        for text in ("Payment failed", "I can't place an order"):
            self.assertEqual(self.planner.classify(text), "checkout")

    def test_mixed_complaint_keeps_stricter_check(self):
        self.planner.ask.return_value = "checkout"
        self.assertEqual(self.planner.classify("Orders fail with SAVE10"), "coupon")

    def test_model_draft_does_not_override_pass(self):
        self.planner.ask.return_value = "The checkout failed."
        self.assertIsNone(self.planner.report({"latest": "pass"}))

    def test_previously_implicated_update_gets_priority(self):
        self.planner.ask.return_value = "P3"
        self.assertEqual(self.planner.choose(["P1", "P2", "P3"], {}, ["P2"]), "P2")
        self.assertIn("past conviction", self.planner.events[0])

    def test_unfamiliar_discount_code(self):
        self.planner.ask.return_value = "checkout"
        self.assertEqual(self.planner.classify("Orders fail with SPRING26"), "coupon")

    def test_no_model(self):
        self.planner.ask.return_value = None
        self.assertEqual(self.planner.classify("Voucher rejected"), "coupon")
        self.assertEqual(self.planner.classify("Something broke"), "checkout")
