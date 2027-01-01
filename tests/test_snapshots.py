import io
import json
import stat
import unittest
import zipfile
from types import SimpleNamespace

from agent.snapshots import bundle, diff, unpack


def fixture(v):
    return SimpleNamespace(
        m={
            "active": ["a", "b"],
            "plugins": {"a": v, "b": v},
            "theme": {"paper": "1"},
            "wordpress": "7.2",
            "php": "8.5.4",
            "schema": v,
        },
        db=v.encode(),
        members={
            f"wp-content/plugins/{k}/plugin.php": (k + v).encode() for k in ["a", "b"]
        },
    )


class Snapshots(unittest.TestCase):
    def test_swap_uses_current_data(self):
        old, new = fixture("1"), fixture("2")
        with zipfile.ZipFile(io.BytesIO(bundle(new, old, ["b"], "checkout"))) as z:
            self.assertEqual(z.read("db.sql"), b"2")
            self.assertEqual(
                json.loads(z.read("config.json"))["plugins"], {"a": "2", "b": "1"}
            )
            self.assertEqual(
                unpack(z.read("files.zip")),
                {
                    "wp-content/plugins/a/plugin.php": b"a2",
                    "wp-content/plugins/b/plugin.php": b"b1",
                },
            )

    def test_migration_is_conservative(self):
        old, new = fixture("1"), fixture("2")
        new.m["updates"] = {"a": {"from": "1", "to": "2", "migration": True}}
        self.assertEqual([d["migration"] for d in diff(old, new)], [True, None])

    def test_reject_unsafe_paths(self):
        for path in (
            "../test",
            "wp-content/plugins/a/../../danger",
            "/etc/file",
            r"wp-content/plugins/..\foo",
            "wp-content/themes/file:evil",
            "wp-content/plugins/link",
        ):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                info = zipfile.ZipInfo(path)
                if path.endswith("link"):
                    info.external_attr = stat.S_IFLNK << 16
                z.writestr(info, b"data")
            with self.assertRaises(ValueError):
                unpack(buf.getvalue())
