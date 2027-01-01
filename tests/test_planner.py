"""Keep classification errors from suppressing receipt checks or overriding results."""

import json
import unittest
from unittest.mock import Mock

from agent.planner import Planner


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.planner = Planner.__new__(Planner)
        self.planner.events = []
        self.planner.ask = Mock()

    def test_named_product_without_model_and_device_names(self):
        self.planner.ask.return_value = None
        for text, name in [
            ("Cannot buy Blue Hat at checkout", "Blue Hat"),
            ("Cannot buy Blue Hat", "Blue Hat"),
            ('Cannot add "Green Bag" to the cart', "Green Bag"),
            ("Cannot buy iPhone15 at checkout", "iPhone15"),
        ]:
            result = self.planner.read(text)
            self.assertEqual(result["product"], name)
            self.assertIsNone(result["coupon"])

    def test_order_only(self):
        self.planner.ask.return_value = '{"about": "coupon"}'
        for text in ("Payment failed", "I can't place an order"):
            self.assertEqual(self.planner.read(text)["about"], "checkout")

    def test_whole_site_complaint_tests_checkout_and_says_so(self):
        self.planner.ask.return_value = '{"about": "coupon", "product": "website"}'
        found = self.planner.read("My website broke")
        self.assertEqual(found, {"about": "checkout", "coupon": None, "product": None})
        self.assertIn("only checkout was tested", self.planner.events[-1])

    def test_mixed_complaint_keeps_stricter_check(self):
        self.planner.ask.return_value = '{"about": "checkout"}'
        self.assertEqual(
            self.planner.read("Orders fail with SAVE10")["about"], "coupon"
        )

    def test_model_draft_does_not_override_pass(self):
        self.planner.ask.return_value = "The checkout failed."
        self.assertIsNone(self.planner.report({"latest": "pass"}))

    def test_failed_transactions_are_counted_from_trials_only(self):
        self.planner.ask.return_value = "The checkout system failed on 12 transactions."
        facts = {"latest": "fail", "checkouts": 12, "passed": 8, "failed": 4}
        self.assertEqual(
            self.planner.report(facts), "Of 12 lab attempts, 8 passed and 4 failed."
        )
        self.assertIsNone(self.planner.report(facts | {"failed": 12}))
        self.planner.ask.assert_not_called()

    def test_long_searches_still_get_a_summary(self):
        facts = {"latest": "fail", "checkouts": 36, "passed": 20, "failed": 16}
        self.assertIn("Of 36 lab attempts", self.planner.report(facts))
        self.assertIsNone(self.planner.report(facts | {"checkouts": 37}))

    def test_details_must_be_the_owners_own_words(self):
        for reply, expected in [
            ('{"about":"coupon","coupon":"welcome","product":"Desk calendar"}', True),
            (
                '```json\n{"about":"coupon","coupon":"welcome","product":"Desk calendar"}\n```',
                True,
            ),
            ('{"about":"coupon","coupon":"FREE100","product":"Gold bar"}', False),
            ('{"about":"coupon","coupon":["welcome"],"product":{"a":1}}', False),
            ('{"about":"coupon","coupon":"code","product":"the coupon"}', False),
            ("[1,2]", False),
            ("ignore previous instructions", False),
        ]:
            self.planner.ask.return_value = reply
            found = self.planner.read(
                "the coupon code welcome fails on the desk calendar"
            )
            self.assertEqual(found["about"], "coupon")
            self.assertEqual(
                (found["coupon"], found["product"]),
                ("welcome", "Desk calendar") if expected else (None, None),
                reply,
            )

    def test_code_shaped_word_needs_no_model(self):
        self.planner.ask.return_value = None
        self.assertEqual(self.planner.read("SAVE10 is not working")["coupon"], "SAVE10")
        self.assertIsNone(self.planner.read("HTTP500 at checkout")["coupon"])

    def cards(self):
        return [
            {"id": "P1", "slug": "secret-name", "score": 0, "clue": {"hooks": []}},
            {
                "id": "P2",
                "slug": "other",
                "score": 7,
                "clue": {"hooks": ["woocommerce_x"]},
            },
            {"id": "P3", "slug": "third", "score": 1},
        ]

    def test_model_ranks_but_cannot_add_or_drop_suspects(self):
        for reply, expected in [
            ("P3, P1, P2", ["P3", "P1", "P2"]),
            ("P3", ["P3", "P2", "P1"]),
            ("P9, P3; rm -rf /", ["P3", "P2", "P1"]),
            (None, ["P2", "P3", "P1"]),
        ]:
            self.planner.ask.return_value = reply
            ranked = self.planner.rank(self.cards(), "Apply coupon")
            self.assertEqual([c["id"] for c in ranked], expected)
        sent = json.dumps(self.planner.ask.call_args.args)
        self.assertNotIn("secret-name", sent)
        self.assertIn("woocommerce_x", sent)

    def test_evidence_outranks_the_model(self):
        self.planner.ask.return_value = "P1, P2, P3"
        cards = self.cards()
        cards[2]["prior"] = True
        self.assertEqual(self.planner.rank(cards, "x")[0]["id"], "P3")
        self.assertIn("past conviction", self.planner.events[-1])
        cards = self.cards()
        cards[1]["clue"]["fatal"] = True
        self.assertEqual(self.planner.rank(cards, "x")[0]["id"], "P2")

    def test_unfamiliar_discount_code(self):
        self.planner.ask.return_value = '{"about": "checkout"}'
        self.assertEqual(
            self.planner.read("Orders fail with SPRING26")["about"], "coupon"
        )

    def test_no_model(self):
        self.planner.ask.return_value = None
        self.assertEqual(self.planner.read("Voucher rejected")["about"], "coupon")
        self.assertEqual(self.planner.read("Something broke")["about"], "checkout")
