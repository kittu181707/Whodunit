"""Run with the agent's FastAPI dependencies installed. No Fly connection."""

import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import patch

if importlib.util.find_spec("fastapi"):
    from agent import server
else:
    server = None


@unittest.skipIf(server is None, "Install requirements.txt to test the board API")
class BoardAPI(unittest.TestCase):
    def setUp(self):
        self.headers = {
            "host": "private.test",
            "origin": "https://private.test",
            "x-whodunit": "board",
        }
        self.request = SimpleNamespace(headers=self.headers)

    def test_read_only_board_cannot_create_backups(self):
        with (
            patch.object(server, "READONLY", True),
            patch.object(server, "execute") as execute,
        ):
            with self.assertRaises(server.HTTPException) as caught:
                server.backup_and_check(self.request)
            self.assertEqual(caught.exception.status_code, 403)
            execute.assert_not_called()

    def test_foreign_origin_and_missing_header_rejected(self):
        for key in ("origin", "x-whodunit"):
            with (
                patch.object(server, "READONLY", False),
                patch.object(server, "execute") as execute,
            ):
                with self.assertRaises(server.HTTPException) as caught:
                    server.backup_and_check(
                        SimpleNamespace(
                            headers=self.headers | {key: "https://another.test"}
                        )
                    )
                self.assertEqual(caught.exception.status_code, 403)
                execute.assert_not_called()

    def test_only_manual_action_requests_fresh_snapshot(self):
        def start(text, started, fresh, store):
            started("fresh" if fresh else "existing")

        with (
            patch.object(server, "READONLY", False),
            patch.object(server, "execute", side_effect=start),
        ):
            self.assertEqual(server.backup_and_check(self.request), {"id": "fresh"})
            self.assertEqual(
                server.start(
                    self.request, server.Complaint(complaint="Back up and check now")
                ),
                {"id": "existing"},
            )

    def test_concurrent_investigation_refused(self):
        with (
            patch.object(server, "READONLY", False),
            patch.object(server, "execute", side_effect=BlockingIOError),
        ):
            with self.assertRaises(server.HTTPException) as caught:
                server.backup_and_check(self.request)
            self.assertEqual(caught.exception.status_code, 409)
