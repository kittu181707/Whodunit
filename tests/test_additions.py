import io
import json
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

from agent.detective import investigate
from agent.snapshots import bundle, compatible, diff, unpack


def pair(active=True, flat=False):
    prior = SimpleNamespace(
        name="before",
        folder="1",
        db=b"old",
        members={"wp-content/plugins/original/a.php": b"1"},
        m={
            "plugins": {"original": "1"},
            "active": ["original"],
            "theme": {"plain": "1"},
            "wordpress": "7",
            "php": "8",
        },
    )
    name = "wp-content/plugins/newthing" + (".php" if flat else "/main.php")
    current = SimpleNamespace(
        name="now",
        folder="2",
        db=b"new",
        members={name: b"added", "wp-content/plugins/original/a.php": b"2"},
        m=prior.m
        | {
            "plugins": {"original": "2", "newthing": "1"},
            "active": ["original"] + (["newthing"] if active else []),
        },
    )
    return prior, current


class Additions(unittest.TestCase):
    def test_removes_only_added_plugin_in_lab(self):
        for active in (True, False):
            for flat in (True, False):
                good, current = pair(active, flat)
                self.assertTrue(compatible(good, current))
                self.assertEqual(
                    [x["change"] for x in diff(good, current)], ["updated", "added"]
                )
                with zipfile.ZipFile(
                    io.BytesIO(bundle(current, good, ["newthing"], "checkout"))
                ) as z:
                    cfg = json.loads(z.read("config.json"))
                    self.assertEqual(cfg["active"], ["original"])
                    self.assertEqual(cfg["removed"], ["newthing"])
                    self.assertEqual(cfg["plugins"], {"original": "2"})
                    self.assertEqual(z.read("db.sql"), b"new")
                    self.assertEqual(
                        unpack(z.read("files.zip")),
                        {"wp-content/plugins/original/a.php": b"2"},
                    )
                self.assertIn("newthing", current.m["plugins"])
                self.assertEqual(len(current.members), 2)
                self.assertFalse(compatible(current, good))

    def test_added_can_be_implicated(self):
        good, current = pair()
        planner = Mock(events=[])
        planner.rank.side_effect = lambda cards, step: list(cards)
        case = {"source": "nightly", "runs": []}

        def play(s, g, swap, *args):
            result = "pass" if "newthing" in swap else "fail"
            return {
                "selection": {"coupon": None},
                "totals": {"total": "3"},
                "outcome": result,
                "step": "Place order",
            }

        investigate(case, good, current, planner, set(), play, lambda: None)
        self.assertEqual(case["verdict"], "solved")
        self.assertIn("newthing added", case["detail"])
        self.assertEqual(case["runs"][-1]["config"], "Remove P2")
