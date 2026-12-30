import unittest
from unittest.mock import Mock, patch

from test_detective import snap

from casebook import execute
from detective import investigate
from scope import preflight


class ScopeTests(unittest.TestCase):
    def test_rejects_before_io(self):
        for text in [
            "blog missing",
            "email after checkout",
            "coupon newsletter",
            "Something broke",
            "test https://example.com/checkout",
        ]:
            with patch("casebook.capture") as capture, self.assertRaises(ValueError):
                execute(text)
            capture.assert_not_called()

    def test_supported(self):
        for text in [
            "My checkout fails",
            "Promo code rejected",
            "I can't place an order",
            "payment failed",
            "Orders won't go through",
        ]:
            self.assertIsNone(preflight(text))

    def test_unsupported_context(self):
        old, new = snap("1", 3), snap("2", 3)
        new.m.update(theme={"new": "2"}, wordpress="6", php="9")
        del new.m["plugins"]["p3"]
        case = {"source": "owner", "complaint": "coupon error", "runs": []}
        play = Mock()
        planner = Mock()
        investigate(case, old, new, planner, set(), play, lambda: None)
        for label in ["WordPress", "PHP", "theme", "removed plugin p3"]:
            self.assertIn(label, case["detail"])
        play.assert_not_called()
        planner.classify.assert_not_called()

    def test_unsupported_direct(self):
        case = {"source": "owner", "complaint": "my account is broken", "runs": []}
        investigate(case, None, None, None, set(), None, lambda: None)
        self.assertEqual(case["verdict"], "unsupported")
