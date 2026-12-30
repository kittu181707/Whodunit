import datetime as dt
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_verified_backups import MemoryBox

from onboarding import package, upload, validate
from ops.assess_replay import assess
from ops.import_store import prepare
from server import extension
from snapshots import bundle, read_pair


class NestedBox(MemoryBox):
    def folder(self, *parts):
        if len(parts) == 1:
            return parts[0]
        parent = self.folder(*parts[:-1])
        existing = self.rows.get(parent, {}).get(parts[-1])
        return existing["id"] if existing else self.put(parent, parts[-1])


class Onboarding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.origin = "https://shop.example"
        self.scenario = {
            "format": 1,
            "timestamp": dt.datetime.now(dt.UTC).isoformat(),
            "origin": self.origin,
            "name": "Arbitrary shop",
            "currency": "EUR",
            "theme": {"test": "2"},
            "plugins": {"checkout": "1"},
            "active": ["checkout/main.php"],
            "wordpress": "7",
            "php": "8",
            "products": [{"name": "Manual", "price": "3.50"}],
            "offers": [],
        }
        for section, slug, version, entry in [
            ("plugins", "checkout", "1", "main.php"),
            ("themes", "test", "2", "style.css"),
        ]:
            folder = self.root / section
            folder.mkdir()
            with zipfile.ZipFile(folder / f"{slug}.{version}.zip", "w") as z:
                z.writestr(slug + "/" + entry, "sample")

    def test_operator_preflight_rejects_secrets(self):
        path = self.root / "export.json"
        path.write_text(json.dumps(self.scenario))
        with self.assertRaisesRegex(ValueError, "private information"):
            prepare(
                path, self.origin, self.root, "Checkout failed with password sample"
            )
        self.assertTrue(prepare(path, self.origin, self.root, "Guest checkout failed"))

    def test_private_import_without_sql(self):
        self.assertEqual(validate(self.scenario, self.origin), self.origin)
        box = NestedBox()
        receipt = upload(box, self.scenario, package(self.scenario, self.root))
        good, current = read_pair(box, receipt)
        self.assertIsNone(good)
        self.assertIsNone(current.db)
        with zipfile.ZipFile(io.BytesIO(bundle(current, current, [], "checkout"))) as z:
            self.assertNotIn("db.sql", z.namelist())
            self.assertEqual(json.loads(z.read("scenario.json")), self.scenario)

    def test_unknown_fields_and_stale_export_rejected(self):
        for patch in [
            {"orders": []},
            {"timestamp": "2020-01-01T00:00:00Z"},
            {"origin": "https://other.example"},
            {"active": ["../other"]},
            {"products": [{"name": "test", "price": "3", "email": "a@b.com"}]},
        ]:
            with self.assertRaises(ValueError):
                validate(self.scenario | patch, self.origin)

    def test_illegal_member_and_missing_package(self):
        with zipfile.ZipFile(self.root / "plugins/checkout.1.zip", "a") as z:
            z.writestr("checkout/../wrong", "no")
        with self.assertRaises(ValueError):
            package(self.scenario, self.root)
        with self.assertRaises(FileNotFoundError):
            package(self.scenario | {"plugins": {"checkout": "9"}}, self.root)

    def test_installable_exporter(self):
        with zipfile.ZipFile(io.BytesIO(extension().body)) as z:
            self.assertEqual(z.namelist(), ["whodunit/whodunit.php"])
            self.assertIn(b"check_admin_referer", z.read(z.namelist()[0]))


class IndependentIncident(unittest.TestCase):
    def test_archived_trials_support_pair(self):
        data = json.loads(
            (
                Path(__file__).parents[1] / "docs/extension-replay/report.json"
            ).read_text()
        )
        case = assess(data)
        self.assertTrue(case["interaction_verified"])
        self.assertIn("undoing both changes", case["detail"])
        self.assertEqual(len(case["validated_alternatives"]), 2)
        self.assertEqual(len(case["runs"]), 8)
        with self.assertRaises(ValueError):
            assess(data[:-1])
