import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

from store.repair import change, digest, fingerprint, finish, qualify, swap


def exchange(a, b):
    if sys.platform.startswith("linux"):
        return swap(a, b)
    temp = a.parent / "temporary"
    a.rename(temp)
    b.rename(a)
    temp.rename(b)


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.orders = root / "orders"
        self.orders.write_bytes(b"recent order")
        self.plugin = root / "current"
        self.folder = root / "private"
        self.alt = self.folder / "alternate"
        for directory, data in ((self.plugin, b"new"), (self.alt, b"old")):
            directory.mkdir(parents=True)
            (directory / "main.php").write_bytes(data)
        self.plan = {
            "state": "same",
            "created": time.time() - 1,
            "expires": time.time() + 600,
            "broken": fingerprint(self.plugin),
            "repair": fingerprint(self.alt),
        }
        self.record = {"plan": self.plan, "phase": "pending"}

    def switch(self, decision=None, state="same"):
        change(
            self.folder,
            self.record,
            self.plugin,
            decision or digest(self.plan),
            lambda: state,
            exchange,
        )

    def test_reject_unauthorized_stale_and_expired(self):
        with self.assertRaisesRegex(ValueError, "exact plan"):
            self.switch("wrong")
        with self.assertRaisesRegex(ValueError, "Store changed"):
            self.switch(state="new order")
        self.plan["expires"] = time.time() - 1
        with self.assertRaisesRegex(ValueError, "Expired"):
            self.switch()
        self.assertEqual(fingerprint(self.plugin), self.plan["broken"])

    def test_success_and_replay(self):
        self.switch()
        finish(self.folder, self.record, self.plugin, True, exchange)
        self.assertEqual(self.record["phase"], "verified")
        self.assertEqual(fingerprint(self.plugin), self.plan["repair"])
        with self.assertRaisesRegex(ValueError, "already used"):
            self.switch()
        self.assertEqual(self.orders.read_bytes(), b"recent order")

    def test_interrupted_after_exchange(self):
        self.switch()
        state = json.loads((self.folder / "state.json").read_text())
        state["phase"] = "switching"
        finish(self.folder, state, self.plugin, False, exchange)
        self.assertEqual(fingerprint(self.plugin), self.plan["broken"])

    def test_failed_recovery_guard(self):
        self.switch()
        (self.alt / "main.php").write_bytes(b"third party change")
        with self.assertRaises(ValueError):
            finish(self.folder, self.record, self.plugin, False, exchange)
        self.assertEqual(self.record["phase"], "manual intervention")

    def test_failed_verification_recovers(self):
        self.switch()
        self.orders.write_bytes(b"order during checkout")
        finish(self.folder, self.record, self.plugin, False, exchange)
        self.assertEqual(fingerprint(self.plugin), self.plan["broken"])
        self.assertEqual(self.orders.read_bytes(), b"order during checkout")

    def test_insufficient_or_migration_evidence(self):
        for migration in [True, None]:
            with self.assertRaisesRegex(ValueError, "migration"):
                qualify(
                    {
                        "stage": "Complete",
                        "archived": True,
                        "verdict": "solved",
                        "cards": [
                            {
                                "slug": "foo",
                                "status": "guilty",
                                "old": "0",
                                "migration": migration,
                            }
                        ],
                    },
                    "foo",
                )
