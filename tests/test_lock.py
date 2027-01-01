import tempfile
import threading
import time
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from agent import casebook


@unittest.skipUnless(find_spec("fcntl"), "The agent runs on Linux")
class Lock(unittest.TestCase):
    def test_board_refresh_cannot_cancel_a_patrol(self):
        import fcntl

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(casebook, "HOME", Path(root)),
        ):
            self.assertFalse(casebook.writing())
            with casebook.exclusive():
                self.assertTrue(casebook.writing())
                with self.assertRaises(BlockingIOError), casebook.exclusive():
                    self.fail("Two writers")
            reading = threading.Event()

            def poll():
                with (Path(root) / ".lock").open("a") as f:
                    fcntl.flock(f, fcntl.LOCK_SH)
                    reading.set()
                    time.sleep(0.3)

            reader = threading.Thread(target=poll)
            reader.start()
            reading.wait(2)
            with casebook.exclusive(wait=2):
                pass
            reader.join()
