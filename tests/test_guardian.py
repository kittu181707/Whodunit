import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent.companion import health, owner_feed, respond
from ops import owner
from ops.desktop import DEMO_ORG, Desktop, resume
from store import maintenance, repair


class Owner(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "owner.sqlite"
        self.plan = {"case": "20261229T123456Z-aaaa", "slug": "plugin"}
        self.key = repair.digest(self.plan)
        self.a = SimpleNamespace(
            **self.plan, action="approve", org=DEMO_ORG, value=self.key, fly="unused"
        )
        self.deliver = Mock(return_value="confirmed")
        self.app = Desktop(self.path, "unused", self.deliver)
        self.record = {"plan": self.plan, "approval": self.key, "phase": "switching"}

    def test_opt_in_dedup_restart_and_uncertain_delivery(self):
        self.assertEqual(self.app.send("one", "incident"), "off")
        self.app.feed = {"events": [{"id": "old", "kind": "incident"}]}
        self.app.settings(True)
        self.assertEqual(self.app.send("old", "incident"), "duplicate")
        self.assertEqual(self.app.send("one", "incident"), "confirmed")
        other = Desktop(self.path, "unused", self.deliver)
        self.assertEqual(other.send("one", "incident"), "duplicate")
        self.deliver.assert_called_once_with("incident")
        self.deliver.return_value = "attempted"
        self.assertEqual(other.send("two", "repair"), "attempted")
        self.deliver.side_effect = OSError
        self.assertEqual(other.send("three", "attention"), "unsuccessful")
        self.app.settings(False)
        self.assertEqual(other.send("four", "attention"), "off")
        self.assertEqual(
            [n["status"] for n in other.snapshot()["notifications"]],
            ["unsuccessful", "attempted", "confirmed"],
        )

    @patch("ops.owner.operator")
    def test_restart_never_approves_ambiguous_jobs(self, operator):
        for change in [
            {"phase": "pending"},
            {"phase": "manual intervention"},
            {"approval": "bad"},
            {"plan": self.plan | {"slug": "other"}},
            {"verification_error": "Timeout"},
        ]:
            operator.reset_mock()
            operator.return_value = self.record | change
            with self.assertRaises(ValueError):
                resume(self.a, Mock())
            operator.assert_called_once_with(self.a, "status")

    @patch("ops.owner.check_restored")
    @patch("ops.owner.operator")
    def test_process_stop_then_restart_once(self, operator, check):
        with (
            patch("ops.owner.main", side_effect=SystemExit),
            self.assertRaises(SystemExit),
        ):
            self.app.run(self.a, Mock())
        operator.side_effect = [
            self.record,
            self.record | {"phase": "original files restored"},
        ]
        check.return_value = {"phase": "restored checkout passed"}
        other = Desktop(self.path, "unused", self.deliver)
        other.reconcile()
        other.reconcile()
        self.assertEqual(
            [i.args[1] for i in operator.call_args_list], ["status", "recover"]
        )
        self.assertEqual(operator.call_args.args[-1], self.key)
        check.assert_called_once()
        self.assertEqual(
            other.snapshot()["jobs"][0]["step"], "restored checkout passed"
        )

    @patch("ops.owner.followup", side_effect=OSError)
    @patch("ops.owner.operator")
    def test_host_failure_pauses_without_second_action(self, operator, follow):
        operator.return_value = self.record | {"phase": "awaiting check"}
        with self.assertRaises(OSError):
            self.app.run(self.a, Mock())
        self.app.reconcile()
        operator.assert_called_once_with(self.a, "approve", self.key)
        self.assertEqual(self.app.snapshot()["jobs"][0]["status"], "paused")

    @patch("ops.owner.invoke")
    def test_background_feed_survives_temporary_failure(self, invoke):
        data = json.dumps({"events": [{"id": "case", "kind": "incident"}], "cases": []})
        self.app.settings(True)
        invoke.side_effect = [OSError(), data, data]
        with patch.object(self.app.stop, "wait", side_effect=[False, False, True]):
            self.app.monitor()
        self.deliver.assert_called_once_with("incident")
        self.assertIsNone(self.app.error)
        self.assertEqual(self.app.snapshot()["notifications"][0]["status"], "confirmed")

    def test_other_organizations_cannot_act(self):
        self.a.org = "other"
        with self.assertRaises(ValueError):
            owner.invoke(self.a, "store", [])
        with patch.object(owner, "main") as main, self.assertRaises(ValueError):
            self.app.run(self.a, Mock())
        main.assert_not_called()
        with (
            patch.dict("os.environ", SPRITE_NAME="whodunit-agent"),
            self.assertRaises(ValueError),
        ):
            maintenance.demo_only()


class Supervision(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.plugin = self.folder / "plugin"
        standby = self.folder / "alternate"
        for p in (standby, self.plugin):
            p.mkdir()
            (p / "index.php").write_text(p.name)
        self.before = {
            "php": "8",
            "wordpress": "7",
            "database": "original",
            "orders": {"count": 7, "digest": "check"},
            "software": "old",
            "schema": "same",
        }
        self.after = self.before | {"software": "new"}
        self.plan = {
            "state": self.before,
            "broken": repair.fingerprint(standby),
            "repair": repair.fingerprint(self.plugin),
            "repaired_software": "new",
        }
        self.record = {
            "plan": self.plan,
            "phase": "awaiting check",
            "approval": repair.digest(self.plan),
        }

    def test_any_drift_blocks_recovery(self):
        repair.ensure_safe(self.record, self.plugin, self.after)
        for key in self.after:
            with self.subTest(key=key), self.assertRaises(ValueError):
                repair.ensure_safe(
                    self.record, self.plugin, self.after | {key: "different"}
                )
        (self.plugin / "changed.php").touch()
        with self.assertRaises(ValueError):
            repair.ensure_safe(self.record, self.plugin, self.after)

    def test_lock_loss_cannot_publish_verified(self):
        @contextmanager
        def fail():
            yield Mock()
            raise OSError("Lost lock")

        with (
            patch.object(repair, "freeze", fail),
            patch.object(repair, "live", return_value=self.after),
            self.assertRaises(OSError),
        ):
            repair.guarded_finish(self.folder, self.record, self.plugin, True)
        disk = json.loads((self.folder / "state.json").read_text())
        self.assertEqual(disk["phase"], "manual intervention")
        self.assertNotIn("database_unchanged", disk)
        self.assertNotIn("preserved_orders", disk)

    def test_receipt_only_after_verification(self):
        @contextmanager
        def hold():
            yield Mock()
            self.assertFalse((self.folder / "state.json").exists())

        with (
            patch.object(repair, "freeze", hold),
            patch.object(repair, "live", return_value=self.after),
        ):
            repair.guarded_finish(self.folder, self.record, self.plugin, True)
        disk = json.loads((self.folder / "state.json").read_text())
        self.assertEqual(disk["phase"], "verified")
        self.assertEqual(disk["preserved_orders"], 7)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.case = {
            "id": "old",
            "stage": "Complete",
            "archived": True,
            "started": "2026-12-30",
            "detail": "Earlier checkout",
            "verdict": "solved",
            "cards": [
                {
                    "slug": "abc",
                    "old": "1",
                    "new": "2",
                    "status": "guilty",
                    "migration": False,
                }
            ],
            "validated_alternatives": [
                {"slug": "abc", "from": "2", "to": "1", "trials": [5, 6]}
            ],
            "repair": {
                "phase": "verified",
                "database_unchanged": True,
                "preserved_orders": 7,
            },
        }

    def test_memory_is_store_specific_and_followup_uses_receipt(self):
        current = {"id": "new"}
        cases = [
            current,
            self.case | {"id": "other", "scenario_origin": "other"},
            self.case | {"id": "pending", "repair": {"phase": "pending"}},
            self.case,
        ]
        memory = respond("Remember my last repair?", current, cases, [])
        self.assertEqual(memory["references"], ["old"])
        reply = respond("Were those orders preserved?", current, cases, [memory])
        self.assertIn("7 orders", reply["answer"])
        self.case["repair"]["database_unchanged"] = False
        self.assertIn(
            "cannot confirm",
            respond("Orders preserved?", current, cases, [memory])["answer"],
        )

    def test_older_references_are_retrievable_without_expanding_default_feed(self):
        from agent import server

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(server, "DATA", Path(folder)),
            patch.object(server, "READONLY", True),
        ):
            visitor = Mock(cookies={})
            for i in range(52):
                token = f"20261230T000000Z-{i:04x}"
                entry = Path(folder) / token
                entry.mkdir()
                (entry / "report.json").write_text(
                    json.dumps(
                        self.case | {"opened": i != 1, "id": token, "source": "owner"}
                    )
                )
            self.assertEqual(len(server.board_snapshot(visitor)["cases"]), 50)
            self.assertEqual(len(server.cases(full=True)["cases"]), 52)
            old = "20261230T000000Z-0000"
            self.assertEqual(
                server.board_snapshot(visitor, include=old)["cases"][-1]["id"], old
            )

    def test_offer_only_qualified_demo_changes(self):
        cases = [
            self.case | extra
            for extra in [
                {"synthetic": True},
                {"scenario_origin": "elsewhere"},
                {"partial_search": True},
                {"published_reproduction": True},
                {"cards": [self.case["cards"][0] | {"old": "2"}]},
                {},
            ]
        ]
        data = owner_feed({"health": health([self.case]), "cases": cases})
        self.assertEqual(len(data["cases"]), 1)
        self.assertNotIn("database", json.dumps(data))
        self.assertNotIn("orders", json.dumps(data))
