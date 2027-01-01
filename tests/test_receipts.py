import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_verified_backups import MemoryBox

from agent.receipts import fetch
from ops import owner


class ReceiptTests(unittest.TestCase):
    def test_box_receipt_is_bound_to_current_case(self):
        box = MemoryBox()
        change = {"slug": "unknown", "from": "4", "to": "3"}
        case = {
            "id": "case",
            "manifest_sha256": "hash",
            "validated_alternatives": [change],
        }
        row = {
            "plan": change | {"case": "case", "manifest": "hash"},
            "database_unchanged": True,
            "phase": "verified",
            "post_check": "fresh",
        }
        folder = box.folder("Repairs", "case")
        for phase in ("pending", "switching", "awaiting check", "recovering"):
            box.put(
                folder,
                phase.replace(" ", "-") + ".json",
                json.dumps(row | {"phase": phase}).encode(),
            )
            self.assertEqual(fetch(box, case)["phase"], phase)
        box.put(folder, "verified.json", json.dumps(row).encode())
        self.assertTrue(fetch(box, case)["database_unchanged"])
        with self.assertRaises(ValueError):
            fetch(box, case | {"manifest_sha256": "different"})

    def test_operator_check_failed(self):
        a = SimpleNamespace(action="approve", value="0" * 64)
        with (
            patch.object(
                owner,
                "operator",
                side_effect=[
                    {"phase": "awaiting check"},
                    {"phase": "awaiting check", "approval": a.value},
                    {"phase": "original files restored"},
                ],
            ) as op,
            patch.object(
                owner, "followup", side_effect=subprocess.TimeoutExpired("verify", 90)
            ),
            self.assertRaises(subprocess.TimeoutExpired),
        ):
            owner.main(a)
        self.assertEqual(
            [call.args[1] for call in op.call_args_list],
            ["approve", "status", "recover"],
        )

    def test_status_cannot_authorize_changes(self):
        a = SimpleNamespace(action="status", value="")
        with (
            patch.object(owner, "operator") as op,
            patch.object(owner, "sync"),
            patch.object(owner, "followup") as check,
        ):
            owner.main(a)
            op.assert_called_once_with(a, "status", "")
            check.assert_not_called()
