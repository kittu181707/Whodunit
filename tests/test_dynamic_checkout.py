"""Checkout contracts with unrelated carts, currencies and plugin versions."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from agent.detective import investigate
from agent.engine import validate_result, verify
from agent.snapshots import bundle, unpack
from lab.measure import (
    BASE,
    NO_PRODUCT,
    checked_choice,
    checked_totals,
    observe,
    stages,
)
from lab.trees import installed


def baseline(coupon="ocean.25"):
    return {
        "selection": {
            "product": 831,
            "name": "Glass & steel",
            "shipping": True,
            "coupon": coupon,
            "checkout": BASE + "/pay/",
            "store": "Seaside",
        },
        "totals": (
            {
                "before": "40,00 EUR",
                "total": "30,00 EUR",
                "discount": "-10,00 EUR",
                "receipt": "30,00 EUR",
            }
            if coupon
            else {"before": "JPY 750", "total": "JPY 750", "receipt": "JPY 750"}
        ),
    }


def snapshot(version):
    plugins = {"one": version, "two": version, "other": "7"}
    return SimpleNamespace(
        name=version,
        folder="1",
        db=("SQL-" + version).encode(),
        m={
            "active": list(plugins),
            "plugins": plugins,
            "theme": {"style": "3"},
            "wordpress": "7",
            "php": "8",
        },
        members={
            f"wp-content/plugins/{key}/main.php": v.encode()
            for key, v in plugins.items()
        },
    )


def passed(cart):
    return {
        **cart,
        "outcome": "pass",
        "steps": stages(cart["selection"]),
        "step": "Place order",
        "total": cart["totals"]["total"],
    }


class Checkout(unittest.TestCase):
    def test_locale_and_money_format(self):
        values = {}
        observe(values, "discount", "−10,00\u00a0EUR", baseline()["totals"])
        self.assertEqual(values["discount"], "-10,00 EUR")
        for coupon in (None, "any-coupon"):
            cart = baseline(coupon)
            self.assertEqual(validate_result(passed(cart), cart), passed(cart))

    def test_every_changed_amount_fails_at_observation(self):
        control = baseline()["totals"]
        for key in control:
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, key):
                observe({}, key, "17,39 EUR", control)

    def test_bad_control_never_sets_expectations(self):
        cart = baseline()
        for change in [
            {"receipt": "9,00 EUR"},
            {"discount": "0,00 EUR"},
            {"total": "40,00 EUR", "receipt": "40,00 EUR"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                checked_totals(cart["selection"], cart["totals"] | change)
        with self.assertRaises(ValueError):
            checked_totals(cart["selection"], baseline(None)["totals"])

    def test_lab_cannot_reselect_or_skip_a_coupon_or_change_baseline(self):
        control = baseline()
        for changed in [baseline(None), baseline("another")]:
            with self.assertRaises(ValueError):
                validate_result(passed(changed), control)
        changed = baseline()
        changed["totals"]["before"] = "900 EUR"
        with self.assertRaises(ValueError):
            validate_result(passed(changed), control)
        with self.assertRaises(ValueError):
            validate_result(
                passed(control) | {"steps": stages(baseline(None)["selection"])},
                control,
            )

    def test_cart_mismatch_is_reported_before_coupon(self):
        cart = baseline()
        result = {
            "selection": cart["selection"],
            "step": "Check cart total",
            "steps": ["Add to cart", "Guest details"],
            "totals": {"before": "42,00 EUR"},
            "outcome": "fail",
        }
        self.assertEqual(validate_result(result, cart), result)

    def test_checkout_only_still_checks_all_amounts(self):
        cart = baseline(None)
        with self.assertRaises(ValueError):
            checked_totals(cart["selection"], cart["totals"] | {"before": "JPY 50"})
        with self.assertRaises(ValueError):
            checked_totals(cart["selection"], cart["totals"] | {"discount": "JPY 20"})

    def test_untrusted_destination(self):
        for link in [
            "https://example.org/pay/",
            BASE + "@example.org/",
            BASE + "0/",
            BASE + "/\\evil",
        ]:
            with self.subTest(link=link), self.assertRaises(ValueError):
                checked_choice(baseline()["selection"] | {"checkout": link})

    def test_no_product_means_no_evidence_or_experiments(self):
        answer = {"outcome": "unavailable", "steps": [], "step": "Select product"}
        with patch("agent.engine.remote", return_value=json.dumps(answer)) as call:
            result = verify(None, None)
            call.assert_called_once()
        with self.assertRaises(ValueError):
            validate_result(answer, baseline())
        play = Mock(return_value=result)
        case = self.investigate(play)
        play.assert_called_once()
        self.assertIn(NO_PRODUCT, case["detail"])
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertNotIn("baseline", case)
        self.assertTrue(all(c["status"] == "unproven" for c in case["cards"]))

    def investigate(self, play):
        case = {"source": "owner", "complaint": "My coupon was rejected", "runs": []}
        planner = Mock(events=[], name="test")
        planner.name = "test"
        planner.read.return_value = {"about": "coupon", "coupon": None, "product": None}
        planner.rank.side_effect = lambda cards, step: list(cards)
        investigate(
            case, snapshot("1"), snapshot("2"), planner, set(), play, lambda: None
        )
        return case

    def test_pins_first_control_for_repeat_latest_and_all_reversions(self):
        control = baseline()

        def play(s, g, swap, kind, n, expected):
            self.assertEqual(s.db, b"SQL-2")
            self.assertEqual(g.db, b"SQL-1")
            self.assertEqual(expected, None if n == 1 else control)
            self.assertEqual(swap, [["one", "two"], [], ["one"], ["two"]][(n - 1) // 2])
            if "one" in swap:
                return passed(control)
            return {"outcome": "fail", "step": "Check total"}

        case = self.investigate(play)
        self.assertEqual(case["verdict"], "solved")
        self.assertEqual(len(case["runs"]), 8)
        self.assertEqual(case["baseline"], control)

    def test_no_coupon_runs_checkout_only(self):
        control = baseline(None)
        play = Mock(return_value=passed(control))
        case = self.investigate(play)
        self.assertEqual(case["kind"], "checkout")
        self.assertNotIn("note", case)
        self.assertEqual(play.call_count, 4)
        self.assertNotIn("Apply coupon", case["runs"][0]["steps"])
        for call in play.call_args_list[1:]:
            self.assertEqual(call.args[3], "checkout")
            self.assertEqual(call.args[-1], control)
        self.assertIn("Only checkout was tested", case["detail"])

    def test_control_bundle_uses_latest_sql_and_every_old_version(self):
        data = bundle(
            snapshot("2"), snapshot("1"), ["one", "two"], "coupon", baseline()
        )
        with ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(z.read("db.sql"), b"SQL-2")
            cfg = json.loads(z.read("config.json"))
            self.assertEqual(cfg["baseline"], baseline())
            self.assertEqual(cfg["plugins"], snapshot("1").m["plugins"])
            self.assertEqual(unpack(z.read("files.zip")), snapshot("1").members)
            self.assertIn("catalog.php", z.namelist())
            self.assertIn("measure.py", z.namelist())

    def test_checkpoint_reuse_by_content_only(self):
        old, new = snapshot("1"), snapshot("2")
        with tempfile.TemporaryDirectory() as root:
            site = Path(root)
            (site / "wp-content/themes").mkdir(parents=True)
            for member, data in old.members.items():
                path = site / member
                path.parent.mkdir(parents=True)
                path.write_bytes(data)
            payload = bundle(new, old, ["one"], "checkout", installed=installed(site))
        with ZipFile(io.BytesIO(payload)) as z:
            cfg = json.loads(z.read("config.json"))
            self.assertEqual(
                set(cfg["reuse"]),
                {"wp-content/plugins/one", "wp-content/plugins/other"},
            )
            self.assertEqual(
                unpack(z.read("files.zip")), {"wp-content/plugins/two/main.php": b"2"}
            )
