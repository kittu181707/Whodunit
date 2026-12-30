import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from ops.console import HOST, create_app
from ops.owner import main, operator
from store.repair import digest


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "case": "20260101T120000Z-ab12",
            "slug": "widget",
            "from": "2",
            "to": "1",
            "expires": time.time() + 90,
        }
        self.runner = Mock(return_value={"plan": self.plan, "phase": "pending"})
        self.client = TestClient(
            create_app("test", "fly", self.runner),
            base_url="http://" + HOST,
            client=("127.0.0.1", 1234),
        )
        self.headers = {"origin": "http://" + HOST, "x-whodunit": "owner"}
        self.req = {"case": self.plan["case"], "slug": "widget", "action": "prepare"}

    def post(self, **changes):
        return self.client.post(
            "/decision", json=self.req | changes, headers=self.headers
        )

    def ready(self):
        for _ in range(30):
            data = self.client.get("/state").json()
            if not data["busy"]:
                return data["record"]
            time.sleep(0.01)
        self.fail("worker busy")

    def test_status_omits_empty_fly_argument(self):
        with (
            patch("ops.owner.invoke", return_value='{"phase":"pending"}') as invoke,
            patch("builtins.print"),
        ):
            operator(SimpleNamespace(case=self.plan["case"]), "status")
        self.assertNotIn("", invoke.call_args.args[2])

    def test_origin_and_host(self):
        self.assertEqual(
            self.client.get("/", headers={"host": "foreign.test"}).status_code, 403
        )
        self.headers["origin"] = "https://foreign.test"
        self.assertEqual(self.post().status_code, 403)
        self.runner.assert_not_called()

    def test_review_digest_required(self):
        decision = {"action": "approve", "confirmed": True, "plan": digest(self.plan)}
        self.assertEqual(self.post(**decision).status_code, 403)
        self.assertEqual(self.post().status_code, 202)
        self.assertEqual(self.ready()["phase"], "pending")
        for change in [{"confirmed": False}, {"slug": "other"}, {"plan": "a" * 64}]:
            self.assertEqual(self.post(**(decision | change)).status_code, 403)
        self.runner.return_value = {
            "plan": self.plan,
            "phase": "verified",
            "database_unchanged": True,
        }
        self.assertEqual(self.post(**decision).status_code, 202)
        self.assertTrue(self.ready()["database_unchanged"])
        self.assertEqual(self.post(**decision).status_code, 403)

    def test_expiration(self):
        self.plan["expires"] = 0
        self.post()
        item = self.ready()
        self.assertEqual(
            self.post(action="approve", confirmed=True, plan=item["plan"]).status_code,
            409,
        )

    def test_failed_repair_needs_fresh_recheck(self):
        with (
            patch(
                "ops.owner.operator",
                side_effect=[
                    {"phase": "awaiting check"},
                    {"phase": "original files restored"},
                    {"phase": "original files restored checkout unresolved"},
                ],
            ) as op,
            patch("ops.owner.sync"),
            patch("ops.owner.followup", side_effect=["failed", "new-check"]) as checks,
        ):
            answer = main(SimpleNamespace(action="approve", value="1" * 64))
            self.assertIn("unresolved", answer["phase"])
            self.assertEqual(checks.call_count, 2)
            self.assertEqual(op.call_args.args[1:], ("record-recovery", "new-check"))
