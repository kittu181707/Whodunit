"""Exercise the private snapshot protocol and connector retries over local sockets."""

import io
import json
import socket
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from socketserver import TCPServer
from unittest.mock import MagicMock, patch

from agent import capture, gateway
from store import backup, inventory, service


class SnapshotRequest(unittest.TestCase):
    def setUp(self):
        server = TCPServer(("127.0.0.1", 0), service.BackupRequest)
        worker = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        private = patch.object(capture, "ENDPOINT", server.server_address)
        private.start()
        self.addCleanup(private.stop)
        self.receipt = {"folder": "123", "manifest_sha256": "a" * 64}

    @patch("store.service.backup")
    def test_trigger_accepts_no_arguments_and_never_upgrades(self, operation):
        operation.return_value = self.receipt
        self.assertEqual(capture.capture(), self.receipt)
        with socket.create_connection(capture.ENDPOINT, timeout=3) as conn:
            conn.sendall(b"BACKUP --upgrade plugin\n")
            self.assertEqual(conn.recv(64), b"INVALID\n")
        operation.assert_called_once_with("current", {})

    @patch("store.service.backup")
    def test_failed_upload_or_bad_receipt_cannot_be_replayed(self, operation):
        operation.side_effect = RuntimeError("incomplete")
        with self.assertRaises(RuntimeError), redirect_stdout(io.StringIO()):
            capture.capture()
        operation.side_effect = None
        operation.return_value = self.receipt | {"folder": "../bad"}
        with self.assertRaises(ValueError):
            capture.capture()
        self.assertEqual(operation.call_count, 2)

    @patch("store.service.backup")
    @patch("agent.capture.time.sleep")
    def test_cold_start_retries_connection_before_sending(self, sleep, operation):
        operation.return_value = self.receipt
        original = socket.create_connection
        with patch(
            "agent.capture.socket.create_connection",
            side_effect=[
                ConnectionRefusedError(),
                original(capture.ENDPOINT, timeout=2),
            ],
        ):
            self.assertEqual(capture.capture(), self.receipt)
        operation.assert_called_once()
        sleep.assert_called_once()


class StoreBackup(unittest.TestCase):
    def test_manifest_is_last_and_receipt_binds_contents(self):
        box = MagicMock()
        box.folder.return_value = "123"
        box.items.return_value = iter([])
        with (
            patch.object(backup, "Box", return_value=box),
            patch.object(backup, "plugin_inventory", return_value={}),
            patch.object(backup, "versions", return_value=("7", "1.1")),
            patch.object(backup, "settings", return_value=("some-theme", set())),
            patch.object(backup, "schema", return_value="schema"),
            patch.object(backup, "archive", return_value=b"archive"),
            patch.object(backup, "run", side_effect=[b"8", b"sql"]) as run,
            redirect_stdout(io.StringIO()),
        ):
            result = backup.backup("current", {})
        self.assertEqual(
            [call.args[0] for call in run.call_args_list], ["php", "mariadb-dump"]
        )
        self.assertEqual(run.call_args.args[0], "mariadb-dump")
        self.assertIn("--single-transaction", run.call_args.args)
        self.assertEqual(
            [c.args[1] for c in box.put.call_args_list],
            ["db.sql", "content.zip", "manifest.json"],
        )
        raw = box.put.call_args.args[2]
        self.assertEqual(result, {"folder": "123", "manifest_sha256": gateway.sha(raw)})
        self.assertEqual(
            json.loads(raw)["files"]["db.sql"]["sha256"], gateway.sha(b"sql")
        )

    def test_inventory_reads_metadata_without_running_wordpress(self):
        with tempfile.TemporaryDirectory() as root:
            site = Path(root)
            plugins = site / "wp-content/plugins"
            theme = site / "wp-content/themes/cinder"
            (site / "wp-includes").mkdir()
            (site / "wp-includes/version.php").write_text("<?php\n$wp_version = '8.1';")
            theme.mkdir(parents=True)
            (theme / "style.css").write_text("/*\nVersion: 3.2\n*/")
            (plugins / "lilac").mkdir(parents=True)
            (plugins / "lilac/main.php").write_text(
                "<?php exit(1);\n/* Plugin Name: A Plugin\n * Version: 2.1.9 */"
            )
            (plugins / "lilac/extra.php").write_text("<?php exit(1);")
            (plugins / "loose.php").write_text(
                "<?php // Plugin Name: Extra\n//Version: 3"
            )
            self.assertEqual(inventory.versions(site, "cinder"), ("8.1", "3.2"))
            plugins_found = inventory.plugin_inventory(site, {"lilac/main.php"})
            self.assertEqual(plugins_found["lilac"]["version"], "2.1.9")
            self.assertEqual(plugins_found["lilac"]["status"], "active")
            self.assertEqual(plugins_found["loose"]["status"], "inactive")
            with self.assertRaises(ValueError):
                inventory.plugin_inventory(site, {"missing/main.php"})

    def test_settings_only_query_and_decode_metadata(self):
        query = MagicMock(
            return_value=b"stylesheet\t616263\nactive_plugins\t613A303A7B7D\n"
        )
        with patch(
            "store.inventory.subprocess.check_output", return_value=b"[]"
        ) as decoder:
            self.assertEqual(inventory.settings(query), ("abc", set()))
            self.assertEqual(query.call_args.args[0], "mariadb")
            self.assertTrue(query.call_args.args[-1].startswith("SELECT "))
            self.assertEqual(decoder.call_args.args[0][:3], ["php", "-n", "-r"])
            self.assertEqual(decoder.call_args.kwargs["input"], b"a:0:{}")
        query.return_value = b"stylesheet\t2E2E2F\n"
        with self.assertRaises(ValueError):
            inventory.settings(query)


class GatewayRetry(unittest.TestCase):
    @patch("agent.gateway.time.sleep")
    @patch("agent.gateway.request")
    def test_transient_read_retry_only(self, request, sleep):
        request.side_effect = [gateway.GatewayError(500), b"ok"]
        self.assertEqual(gateway.call("url"), b"ok")
        sleep.assert_called_once()
        for code, body, attempts in [
            (500, b"upload", 1),
            (403, None, 1),
            (503, None, 3),
        ]:
            request.reset_mock()
            request.side_effect = gateway.GatewayError(code)
            with self.assertRaises(gateway.GatewayError):
                gateway.call("url", body=body)
            self.assertEqual(request.call_count, attempts)

    @patch("agent.gateway.time.sleep")
    @patch("agent.gateway.http.client.HTTPConnection")
    def test_dormant_box_get_waits_for_renewal(self, http, sleep):
        reply = http.return_value.getresponse.return_value
        reply.status = 500
        reply.read.return_value = b'{"error":"gateway error: :oauth_unreachable"}'
        url = gateway.GATEWAY + "/box/id/2.0/folders/0"
        with self.assertRaises(gateway.GatewayError):
            gateway.call(url)
        self.assertEqual(sleep.call_count, 8)
        self.assertGreaterEqual(sum(c.args[0] for c in sleep.call_args_list), 80)
        sleep.reset_mock()
        with self.assertRaises(gateway.GatewayError):
            gateway.call(url, body=b"upload")
        sleep.assert_not_called()

    @patch("agent.gateway.http.client.HTTPSConnection")
    @patch("agent.gateway.http.client.HTTPConnection")
    def test_get_redirect_preserves_limit(self, http, https):
        first = http.return_value.getresponse.return_value
        first.status = 302
        first.getheader.return_value = "https://dl.boxcloud.com/download"
        last = https.return_value.getresponse.return_value
        last.status = 200
        last.read.return_value = b"data"
        self.assertEqual(gateway.call(gateway.GATEWAY + "/box/file", limit=4), b"data")
        last.read.assert_called_once_with(5)
