"""Boot each Sprite payload without the checkout or any Fly credentials."""

import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from ops.deploy import add_runtime


class SpriteBundle(unittest.TestCase):
    def unpack(self, role):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = Path(tmp.name) / "app"
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            add_runtime(archive, role)
        data.seek(0)
        with tarfile.open(fileobj=data, mode="r:gz") as archive:
            archive.extractall(dest, filter="data")
        self.assertFalse((dest / "ops").exists())
        return dest

    def launch(self, root, *args):
        env = dict(os.environ, WHODUNIT_REVIEW=str(root.parent / "cases"))
        env.pop("PYTHONPATH", None)
        result = subprocess.run(
            [sys.executable, *args],
            cwd=root,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_agent_keeps_existing_service_and_automation_commands(self):
        root = self.unpack("agent")
        self.assertFalse((root / "store").exists())
        self.assertIn("--nightly", self.launch(root, "casebook.py", "--help"))
        self.launch(
            root,
            "-c",
            """
from pathlib import Path
from fastapi.testclient import TestClient
from server import app, cases
from casebook import execute
from companion import owner_feed
from receipts import sync
from agent.engine import HOME
from agent.snapshots import ROOT

assert HOME == Path.cwd().parent / "cases"
assert (ROOT / "lab" / "verify.py").is_file()
with TestClient(app) as client:
    for url in ["/", "/static/board.js", "/api/board", "/wordpress/whodunit.zip"]:
        assert client.get(url).status_code == 200, url
""",
        )

    def test_store_has_shared_helpers_but_no_board_or_agent(self):
        root = self.unpack("store")
        self.assertFalse((root / "agent" / "server.py").exists())
        self.assertFalse((root / "agent" / "static").exists())
        self.launch(root, "-c", "import store.service, store.repair")
