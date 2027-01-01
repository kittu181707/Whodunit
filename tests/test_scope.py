import unittest
from unittest.mock import Mock, patch

from test_detective import snap

from agent.casebook import execute
from agent.detective import investigate
from agent.scope import preflight, site_wide


class ScopeTests(unittest.TestCase):
    def test_rejects_before_io(self):
        for text in [
            "blog missing",
            "email after checkout",
            "coupon newsletter",
            "Something broke",
            "my images are broken",
            "My product images are broken on iPhone15",
            "The homepage banner for Summer2026 is missing",
            "The blog post for spring2026 is missing",
            "Summer2026 newsletter failed",
            "Order confirmation emails are not sent",
            "The discount newsletter isn't sending",
            "Checkout logo is the wrong color",
            "Refund payment failed",
            "PHP8 not working",
            "In order to change the blog I need help",
            "test https://example.com/checkout",
        ]:
            with (
                patch("agent.casebook.capture") as capture,
                self.assertRaises(ValueError),
            ):
                execute(text)
            capture.assert_not_called()

    def test_supported(self):
        for text in [
            "My checkout fails",
            "Promo code rejected",
            "I can't place an order",
            "payment failed",
            "Orders won't go through",
            "Customers can't buy anything",
            "Customers can’t buy anything",
            "Nobody can order since last night",
            "People cannot pay",
            "I can't complete my purchase",
            "SAVE10 is not working",
            "save10 rejected",
            "Add to cart does not work",
            "Checkout broke after I updated the newsletter plugin",
            "Checkout fails after entering email",
            "Payment page shows an error after login",
            "Checkout layout is broken and customers can't pay",
            "Checkout keeps failing, no confirmation email",
        ]:
            self.assertIsNone(preflight(text))
            self.assertFalse(site_wide(text))

    def test_whole_site_complaint_runs_checkout(self):
        for text in [
            "My website broke",
            "my site is down",
            "My shop is broken",
            "There is a problem with my store",
            "My website isn’t working",
            "Hey, my website broke. Can you find me what's the reason behind it?",
        ]:
            self.assertIsNone(preflight(text))
            self.assertTrue(site_wide(text))

    def test_site_words_do_not_admit_other_topics(self):
        for text in [
            "My website logo is broken",
            "The blog on my site is missing",
            "My store emails are not sent",
            "My website is lovely",
            "my site broke https://example.com",
        ]:
            self.assertIsNotNone(preflight(text))
            self.assertFalse(site_wide(text) and preflight(text) is None)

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
        planner.read.assert_not_called()

    def test_unsupported_direct(self):
        case = {"source": "owner", "complaint": "my account is broken", "runs": []}
        investigate(case, None, None, None, set(), None, lambda: None)
        self.assertEqual(case["verdict"], "unsupported")
