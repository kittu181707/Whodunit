import copy
import os
import unittest
from unittest.mock import patch

from test_snapshots import fixture

from agent.casebook import attempt_budget
from agent.snapshots import compatible, diff
from ops.compare_search import evaluate


class Software(unittest.TestCase):
    def test_cache_noise_and_code(self):
        a = fixture("1")
        b = copy.deepcopy(a)
        base = "wp-content/plugins/a/"
        for name in ("debug.log", "cache/values.json", "logs/engine.log", ".tmp"):
            b.members[base + name] = b"log"
        self.assertFalse(diff(a, b))
        b.members[base + "cache/renderer.php"] = b"new code"
        (change,) = diff(a, b)
        self.assertEqual(change["change"], "content")
        self.assertIsNone(change["migration"])
        self.assertNotEqual(change["before_sha256"], change["after_sha256"])

    def test_same_version_replacement_deletion_and_flat_file(self):
        for name in ("a/plugin.php", "a.php", "a/site.js", "a/template.html"):
            a = fixture("1")
            path = "wp-content/plugins/" + name
            a.members[path] = b"one"
            b = copy.deepcopy(a)
            b.members[path] = b"two"
            self.assertEqual(diff(a, b)[0]["slug"], "a")
            del b.members[path]
            self.assertEqual(diff(a, b)[0]["change"], "content")

    def test_theme_content_has_no_supported_repair(self):
        a = fixture("1")
        b = copy.deepcopy(a)
        b.members["wp-content/themes/paper/index.php"] = b"new"
        self.assertFalse(compatible(a, b))

    def test_bounded_search(self):
        for n in range(16):
            verdict, used = evaluate(16, [n], "single", 12)
            self.assertEqual(verdict, "exact")
            self.assertLessEqual(used, 12)
        self.assertEqual(evaluate(64, [57], "single", 20)[0], "exact")
        self.assertEqual(evaluate(16, [3, 15], "interaction", 36)[0], "exact")
        for kind in ("independent", "intermittent"):
            self.assertEqual(evaluate(16, [3, 15], kind, 36)[0], "inconclusive")

    def test_limits(self):
        for value in ("-1", "1", "3", "37", "unlimited"):
            with (
                patch.dict(os.environ, WHODUNIT_ATTEMPTS=value),
                self.assertRaises(ValueError),
            ):
                attempt_budget()
