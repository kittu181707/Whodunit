import json
import tempfile
import unittest
from pathlib import Path

from test_verified_backups import MemoryBox

from agent.casebook import archive, group_alert


class History(unittest.TestCase):
    def test_readback_and_corrupt_retry(self):
        box = MemoryBox()
        case = {
            "id": "case",
            "opened": True,
            "runs": [{"n": 1, "config": "Control"}],
            "verdict": "inconclusive",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "1").mkdir()
            (root / "1/checkout.png").write_bytes(b"png")
            archive(box, case, root, lambda: None)
            self.assertEqual(case["evidence"]["01-checkout.png"]["bytes"], 3)
            box.files[box.rows[case["box"]]["01-checkout.png"]["id"]] = b"bad"
            with self.assertRaisesRegex(ValueError, "read-back"):
                archive(box, case, root, lambda: None)

    def test_consecutive_alerts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(4):
                case = {
                    "id": str(i),
                    "source": "nightly",
                    "verdict": "healthy" if i == 2 else "inconclusive",
                    "detail": "failed",
                    "runs": [],
                    "opened": False,
                    "stage": "Complete",
                }
                group_alert(case, root)
                self.assertEqual(case["opened"], i in (0, 3))
                if i == 1:
                    self.assertEqual(case["repeat_of"], "0")
                folder = root / str(i)
                folder.mkdir()
                (folder / "report.json").write_text(json.dumps(case))
