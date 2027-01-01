import json
import unittest
from typing import ClassVar
from unittest.mock import patch

from agent.planner import Planner


class Connector(unittest.TestCase):
    row: ClassVar = {
        "provider": "custom_api",
        "display_name": "whodunit-openrouter",
        "base_api_url": "https://openrouter.ai",
        "upstream_host": "openrouter.ai",
        "gateway_base_url": "http://sprite.internal/v1/gateway/custom_api/id",
    }

    def test_free_model_provenance(self):
        with (
            patch("agent.planner.connections", return_value=[self.row]),
            patch("agent.planner.call") as call,
        ):
            planner = Planner()
            for model in ("a/one", "b/two"):
                call.return_value = json.dumps(
                    {
                        "model": model,
                        "choices": [{"message": {"content": '{"about": "coupon"}'}}],
                    }
                )
                self.assertEqual(planner.read("discount failed")["about"], "coupon")
                url, body = call.call_args.args
                self.assertEqual(
                    url, self.row["gateway_base_url"] + "/api/v1/chat/completions"
                )
                self.assertEqual(json.loads(body)["model"], "openrouter/free")
                self.assertIn(model, planner.name)
            self.assertEqual(len(planner.models), 2)

    def test_unrelated_custom_connector_never_receives_complaints(self):
        for rows in [
            [self.row | {"upstream_host": "example.com"}],
            [self.row, self.row],
        ]:
            with patch("agent.planner.connections", return_value=rows):
                self.assertIsNone(Planner().url)
