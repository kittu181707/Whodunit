"""Temporary Box objects and verifier results exercise selection without Fly access."""

import io
import json
import tempfile
import unittest
import zipfile
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from agent import casebook
from agent.detective import investigate
from agent.gateway import sha
from agent.snapshots import checkout_record, passed, read_pair
from lab.measure import BASE, stages


def browser():
    choice = {
        "product": 88,
        "name": "Ribbon",
        "store": "Haberdashery",
        "coupon": None,
        "checkout": BASE + "/checkout",
        "shipping": False,
    }
    return {
        "selection": choice,
        "steps": stages(choice),
        "step": "Place order",
        "outcome": "pass",
        "total": "55 kr",
        "totals": {"before": "55 kr", "receipt": "55 kr", "total": "55 kr"},
    }


def check(box, outcome="pass", case_id="20261231T080000Z-abcd", requested=None):
    good, current = read_pair(box, requested)
    case = {
        "id": case_id,
        "source": "backup",
        "runs": [],
        "opened": True,
        "complaint": "Check",
    }
    planner = Mock(events=[])
    planner.name = "Scripted verifier"
    play = Mock(return_value=browser() | {"outcome": outcome})
    investigate(case, good, current, planner, set(), play, lambda: None)
    planner.read.assert_not_called()
    with tempfile.TemporaryDirectory() as folder:
        casebook.archive(box, case, Path(folder), lambda: None)
    return case


class MemoryBox:
    def __init__(self):
        self.rows = {}
        self.files = {}

    def folder(self, *parts):
        return "/".join(parts)

    def items(self, parent):
        return iter(self.rows.get(parent, {}).values())

    def get(self, file_id, limit):
        data = self.files[file_id]
        assert len(data) <= limit
        return data

    def put(self, parent, name, data=None):
        key = str(100 + len(self.files))
        self.rows.setdefault(parent, {})[name] = {
            "id": key,
            "name": name,
            "type": "folder" if data is None else "file",
            "size": len(data or b""),
        }
        self.files[key] = data
        return key

    def snapshot(self, minute, label="", complete=True):
        name = f"20261230T08{minute:02}00Z" + ("-" + label if label else "")
        folder = self.put("Backups", name)
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("wp-content/plugins/demo/main.php", "plugin")
        manifest = {
            "theme": {"theme": "1"},
            "php": "8",
            "wordpress": "7",
            "plugins": {"demo": "1"},
            "active": ["demo"],
            "files": {},
        }
        if label:
            manifest["label"] = label
        for key, body in [("db.sql", name.encode()), ("content.zip", data.getvalue())]:
            self.put(folder, key, body)
            manifest["files"][key] = {"bytes": len(body), "sha256": sha(body)}
        raw = json.dumps(manifest).encode()
        if complete:
            self.put(folder, "manifest.json", raw)
        return {"folder": folder, "manifest_sha256": sha(raw)}


class VerifiedBackups(unittest.TestCase):
    def setUp(self):
        self.box = MemoryBox()

    def test_first_backup_needs_two_latest_passes_despite_good_label(self):
        self.box.snapshot(1, "good")
        self.assertIsNone(read_pair(self.box)[0])
        c = check(self.box)
        self.assertIsNone(c["good"])
        self.assertEqual([r["config"] for r in c["runs"]], ["Latest", "Latest"])
        self.assertTrue(passed(checkout_record(c)))
        good, current = read_pair(self.box)
        self.assertIs(good, current)
        self.assertEqual(good.verified_by, c["id"])
        self.assertEqual(c["verdict"], "healthy")

    def test_failed_first_check_is_never_a_reference(self):
        self.box.snapshot(2, "good")
        c = check(self.box, "fail")
        self.assertEqual(c["verdict"], "inconclusive")
        self.assertIsNone(read_pair(self.box)[0])
        self.assertEqual(c["cards"], [])

    def test_newest_pass_by_backup_time_beats_label_and_check_time(self):
        old = self.box.snapshot(1, "good")
        check(self.box, case_id="20261231T100000Z-0001")
        recent = self.box.snapshot(2, "broken")
        c = check(self.box, case_id="20261231T090000Z-0002")
        self.assertEqual(c["backups"], [old["folder"], recent["folder"]])
        # The backup and database changed, but the installed plugins did not.
        self.assertEqual([r["config"] for r in c["runs"]], ["Latest", "Latest"])
        self.assertTrue(c["direct"])
        self.assertTrue(passed(checkout_record(c)))
        self.box.snapshot(3, "good")
        latest = self.box.snapshot(4)
        self.box.snapshot(5, "incomplete", complete=False)
        good, current = read_pair(self.box)
        self.assertEqual(good.folder, recent["folder"])
        self.assertEqual(current.folder, latest["folder"])
        self.assertEqual(good.verified_by, c["id"])

    def test_unchanged_plugins_failed_copy_cannot_replace_working_reference(self):
        working = self.box.snapshot(1)
        check(self.box)
        self.box.snapshot(2)
        c = check(self.box, "fail", case_id="20261231T180000Z-0002")
        self.assertEqual(c["verdict"], "inconclusive")
        self.assertEqual(c["cards"], [])
        self.assertEqual([r["config"] for r in c["runs"]], ["Latest", "Latest"])
        self.assertEqual(read_pair(self.box)[0].folder, working["folder"])

    def test_recheck_failure_invalidates_prior_pass(self):
        self.box.snapshot(1)
        check(self.box)
        c = check(self.box, "fail", case_id="20261231T180000Z-0001")
        self.assertTrue(c["direct"])
        self.assertIsNone(read_pair(self.box)[0])

    def test_controls_or_changed_totals_cannot_qualify(self):
        self.box.snapshot(1)
        c = check(self.box)
        for update in [
            {"attempt": 1},
            {"outcome": "fail"},
            {"config": "Control"},
            {"reverted": ["p"]},
            {"step": "Check total"},
            {"steps": []},
            {"total": "wrong"},
            {"backup": "other"},
        ]:
            record = checkout_record(json.loads(json.dumps(c)))
            record["runs"][1].update(update)
            with self.subTest(update=update):
                self.assertFalse(passed(record))
        c["runs"][1]["config"] = "Revert P1"
        self.assertFalse(passed(checkout_record(c)))
        c["runs"][0]["config"] = "Control"
        self.assertIsNone(checkout_record(c))

    def test_manifest_changes_or_malformed_checks_cannot_reuse_a_pass(self):
        ref = self.box.snapshot(1, "current")
        check(self.box)
        check_id = next(self.box.items("Checks"))["id"]
        old = self.box.files[check_id]
        self.box.files[check_id] = b"malformed"
        self.assertIsNone(read_pair(self.box)[0])
        self.box.files[check_id] = old
        manifest = self.box.rows[ref["folder"]]["manifest.json"]["id"]
        self.box.files[manifest] += b"\n"
        self.assertIsNone(read_pair(self.box)[0])

    def test_requested_backup_is_pinned_even_if_another_arrives(self):
        intended = self.box.snapshot(2)
        self.box.snapshot(3)
        self.assertEqual(read_pair(self.box, intended)[1].folder, intended["folder"])
        for requested in [
            self.box.snapshot(4, complete=False),
            intended | {"folder": "9999"},
            intended | {"manifest_sha256": "0" * 64},
        ]:
            with self.subTest(requested=requested), self.assertRaises(ValueError):
                read_pair(self.box, requested)

    def test_corrupt_current_fails_instead_of_rolling_back(self):
        self.box.snapshot(1)
        check(self.box)
        current = self.box.snapshot(2)
        db = self.box.rows[current["folder"]]["db.sql"]["id"]
        self.box.files[db] = b"!" * len(self.box.files[db])
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_pair(self.box)

    def test_capture_failure_does_not_launch_any_experiment(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(casebook, "HOME", Path(root)),
            patch.object(casebook, "exclusive", lambda wait=0: nullcontext()),
            patch.object(casebook, "capture", side_effect=RuntimeError("not ready")),
            patch.object(casebook, "read_pair") as pair,
            patch.object(casebook, "trial") as trial,
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(RuntimeError):
                casebook.execute("fresh", fresh=True)
            pair.assert_not_called()
            trial.assert_not_called()
            report = json.loads(next(Path(root).glob("*/report.json")).read_text())
            self.assertEqual(report["runs"], [])
            self.assertIn("No older backup was tested", report["detail"])
