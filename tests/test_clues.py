"""Clues order the suspects. They must stay small and never quote plugin code."""

import json
import unittest
from types import SimpleNamespace

from test_detective import evaluate

from agent.clues import collect, lead, php_errors, touched_hooks


def side(files):
    return SimpleNamespace(
        members={"wp-content/plugins/" + k: v.encode() for k, v in files.items()}
    )


OLD = """<?php
add_filter('woocommerce_coupon_is_valid', function ($valid, $coupon) {
    $secret = 'sk-private-token';
    return $valid && $coupon->get_meta('members') !== 'yes';
}, 10, 2);
"""


class Clues(unittest.TestCase):
    def cards(self, log=""):
        good = side({"offers/a.php": OLD, "seo/a.php": "<?php // 1", "x.php": "1"})
        now = side(
            {
                "offers/a.php": OLD.replace("!== 'yes'", "=== 'no'"),
                "seo/a.php": "<?php // 2",
                "x.php": "2",
            }
        )
        cards = [
            {"id": f"P{i}", "slug": s} for i, s in enumerate(("seo", "offers", "x"), 1)
        ]
        collect(cards, good, now, "Apply coupon", log)
        return cards

    def test_changed_coupon_rule_is_the_motive(self):
        seo, offers, _ = self.cards()
        self.assertGreater(offers["score"], seo["score"])
        self.assertIn("coupon rules (woocommerce_coupon_is_valid)", offers["motive"])
        self.assertIn("No link to checkout", seo["motive"])
        self.assertNotIn("sk-private", json.dumps(offers))
        self.assertNotIn("members", json.dumps(offers))

    def test_fatal_error_points_at_one_plugin(self):
        log = "PHP Fatal error: boom in /srv/wp-content/plugins/seo/a.php:3"
        cards = self.cards(log)
        self.assertEqual(lead(cards)["slug"], "seo")
        self.assertIn("crashed", cards[0]["motive"])
        both = log + "\nPHP Fatal error: in /srv/wp-content/plugins/x.php:1"
        self.assertIsNone(lead(self.cards(both)))
        self.assertEqual(php_errors("in /plugins/seo-extra/a.php", "seo"), (0, 0))

    def test_unchanged_files_give_no_hooks(self):
        same = {"a.php": OLD.encode()}
        self.assertEqual(touched_hooks(same, same), {})
        self.assertEqual(set(touched_hooks({}, same)), {"woocommerce_coupon_is_valid"})

    def test_crash_is_tested_before_splitting_a_large_batch(self):
        log = "PHP Fatal error: x in /wp-content/plugins/p7/main.php:1"

        def blame(slug):
            return lambda latest, swap, num: (
                "fail" if latest and slug not in swap else "pass"
            )

        case = evaluate(blame("p7"), 8, log=log)
        self.assertEqual(case["verdict"], "solved")
        self.assertEqual(len(case["runs"]), 8)
        self.assertFalse(case["partial_search"])
        # A misleading log costs two runs, never a wrong name.
        for culprit in range(1, 9):
            case = evaluate(blame(f"p{culprit}"), 8, log=log)
            named = [c["slug"] for c in case["cards"] if c["status"] == "guilty"]
            self.assertIn(named, ([], [f"p{culprit}"]))
            self.assertEqual(named, [f"p{culprit}"], case["detail"])
