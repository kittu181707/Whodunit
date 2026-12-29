"""Offline regression tests only. No Fly or Box account is used."""

import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from phase0 import agent, probe

BASE = probe.V2 + "/box/conn_test"
BOX = {"provider": "box", "gateway_base_url": BASE}


def response(status, body=b"", location=""):
    result = MagicMock(status=status)
    result.read = io.BytesIO(body).read
    result.getheader.return_value = location
    return result


class ProvisioningTests(unittest.TestCase):
    def test_version_floor(self):
        for version in ("flyctl.exe v0.5.19", "unknown", "flyctl v0.5.33"):
            with self.assertRaises(agent.Blocked):
                agent.check_version(version)
        agent.check_version("flyctl.exe v0.5.34 windows/arm64")
        agent.check_version("flyctl v0.10.0")

    def test_do_not_create_on_bad_inventory(self):
        for data in (None, {}, {"sprites": [None]}, {"sprites": [], "has_more": True}):
            with self.assertRaises(agent.Blocked):
                agent.should_create(data, True)

    def test_count_all_states_and_reuse_agent(self):
        inventory = {
            "sprites": [
                {"name": name, "status": state}
                for name, state in zip("abc", ("cold", "warm", "suspended"))
            ]
        }
        with self.assertRaises(agent.Blocked):
            agent.should_create(inventory, True)
        inventory["sprites"][0]["name"] = agent.AGENT
        self.assertFalse(agent.should_create(inventory, True))

    def test_creation_requires_opt_in(self):
        with self.assertRaises(agent.Blocked):
            agent.should_create({"sprites": []}, False)
        self.assertTrue(agent.should_create({"sprites": []}, True))

    @patch("phase0.agent.run")
    def test_new_agent_gets_only_probe_code_by_default(self, run):
        run.side_effect = [
            "flyctl v0.5.43",
            '{"sprites":[]}',
            json.dumps({"name": agent.AGENT}),
            "",
        ]
        agent.execute(
            SimpleNamespace(fly="flyctl", org="test", create=True, box_folder=None)
        )
        create, execute = run.call_args_list[-2:]
        self.assertIn("--no-start", create.args)
        self.assertIn(agent.AGENT, execute.args)
        self.assertNotIn("--box-folder", execute.args)
        self.assertEqual(execute.kwargs["stdin"], agent.PROBE.read_bytes())

    @patch("phase0.agent.subprocess.run")
    def test_billing_error_is_terminal(self, run):
        run.return_value = SimpleNamespace(
            returncode=1, stdout=b"", stderr=b"(status 402)"
        )
        with self.assertRaisesRegex(agent.Blocked, "402"):
            agent.run("flyctl", "sprites", "list")
        run.assert_called_once()


class GatewayTests(unittest.TestCase):
    @patch("phase0.probe.request_list")
    def test_gateway_order_and_returned_base(self, fetch):
        fetch.side_effect = [{"connections": [BOX]}, None]
        self.assertEqual(probe.discover()[0], BASE)
        self.assertEqual(
            [call.args[0] for call in fetch.call_args_list], [probe.V2, probe.V1]
        )

    @patch("phase0.probe.request_list")
    def test_no_silent_legacy_fallback(self, fetch):
        fetch.side_effect = [None, {"connections": []}]
        with self.assertRaisesRegex(probe.ProbeError, "Sprites 1"):
            probe.discover()

    @patch("phase0.probe.request_list")
    def test_no_untrusted_or_ambiguous_destination(self, fetch):
        for boxes in (
            [],
            [BOX, BOX],
            [{"provider": "box"}],
            [dict(BOX, gateway_base_url="https://example.org/box/conn_test")],
        ):
            fetch.side_effect = [{"connections": boxes}, None]
            with self.assertRaises(probe.ProbeError):
                probe.discover()

    @patch("phase0.probe.request_list")
    def test_restricted_connector(self, fetch):
        fetch.side_effect = [
            {"connections": [], "restricted": [{"provider": "box"}]},
            None,
        ]
        with self.assertRaisesRegex(probe.ProbeError, "denied"):
            probe.discover()

    @patch("phase0.probe.request_list", return_value={"connections": []})
    def test_no_upload_without_route_evidence(self, fetch):
        with self.assertRaises(probe.ProbeError):
            probe.upload_path("")

    @patch("phase0.probe.request_list")
    def test_provider_notes_with_empty_examples(self, fetch):
        note = {"body": "Use /2.0 for the Box API and /upload for direct uploads."}
        metadata = {
            "provider": "box",
            "examples": [],
            "presentation": {"usage_notes": [note]},
        }
        fetch.return_value = {"provider": metadata}
        self.assertEqual(probe.upload_path(""), "/upload/files/content")
        fetch.assert_called_once_with(probe.V2, "/list?provider=box")
        metadata["provider"] = "other"
        with self.assertRaises(probe.ProbeError):
            probe.upload_path("")

    @patch("phase0.probe.http.client.HTTPSConnection")
    @patch("phase0.probe.http.client.HTTPConnection")
    def test_multipart_and_signed_redirect(self, http, https):
        body = b"offline-test"
        http.return_value.getresponse.side_effect = [
            response(201, b'{"entries":[{"id":"41"}]}'),
            response(302, location="https://dl.boxcloud.com/a?signature=private"),
        ]
        https.return_value.getresponse.return_value = response(200, body)
        output = io.StringIO()
        with (
            patch.object(probe, "SIZE", len(body)),
            patch.object(probe.os, "urandom", return_value=body),
            redirect_stdout(output),
        ):
            probe.round_trip(BASE, "POST /upload/files/content", "12")
        first, second = http.return_value.request.call_args_list
        fields, file_data, end = first.kwargs["body"]
        self.assertLess(
            fields.index(b'name="attributes"'), fields.index(b'name="file"')
        )
        self.assertIn(b'"id": "12"', fields)
        self.assertEqual(file_data, body)
        self.assertEqual(
            int(first.kwargs["headers"]["Content-Length"]),
            len(fields + file_data + end),
        )
        self.assertNotIn("Authorization", first.kwargs["headers"])
        self.assertEqual(
            second.args, ("GET", "/v1/gateway/box/conn_test/2.0/files/41/content")
        )
        https.return_value.request.assert_called_once_with(
            "GET", "/a?signature=private"
        )
        self.assertNotIn("signature", output.getvalue())

    @patch("phase0.probe.http.client.HTTPSConnection")
    @patch("phase0.probe.http.client.HTTPConnection")
    def test_refuse_redirect_outside_box(self, http, https):
        for url in (
            "http://dl.boxcloud.com/x",
            "https://dl.boxcloud.com.example.org/x",
        ):
            http.return_value.getresponse.return_value = response(302, location=url)
            with self.assertRaisesRegex(probe.ProbeError, "redirect"):
                probe.download(BASE, "41", 3)
        https.assert_not_called()

    @patch("phase0.probe.http.client.HTTPConnection")
    def test_failed_upload_never_downloads(self, http):
        http.return_value.getresponse.return_value = response(403)
        with (
            patch.object(probe, "SIZE", 32),
            self.assertRaisesRegex(probe.ProbeError, "upload failed"),
        ):
            probe.round_trip(BASE, "POST /upload/files/content", "12")
        http.assert_called_once()

    @patch("phase0.probe.http.client.HTTPConnection")
    def test_truncation_or_tampering_is_a_failure(self, http):
        for payload, reason in [
            (b"bad", "checksum"),
            (b"ba", "Truncated"),
            (b"badd", "Oversize"),
        ]:
            http.return_value.getresponse.side_effect = [
                response(201, b'{"entries":[{"id":"41"}]}'),
                response(200, payload),
            ]
            with (
                patch.object(probe, "SIZE", 3),
                patch.object(probe.os, "urandom", return_value=b"abc"),
                self.assertRaisesRegex(probe.ProbeError, reason),
            ):
                probe.round_trip(BASE, "POST /upload/files/content", "12")
