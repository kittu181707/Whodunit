import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import server
from agent.sitecheck import address, target


class URLTest(unittest.TestCase):
    def test_mixed_dns(self):
        with (
            patch(
                "socket.getaddrinfo",
                return_value=[
                    (0, 0, 0, 0, (ip, 443)) for ip in ("1.1.1.1", "127.0.0.1")
                ],
            ),
            self.assertRaises(ValueError),
        ):
            address("invalid.test")

    def test_only_plain_pages(self):
        self.assertEqual(
            target("https://shop.example/catalog/"), ("shop.example", "/catalog/")
        )
        for url in (
            "http://shop.example",
            "https://user@shop.example",
            "https://shop.example/?add-to-cart=3",
            "https://shop.example/wp-admin/",
            "https://127.0.0.1",
        ):
            with self.assertRaises(ValueError):
                target(url)

    def test_bound_site_only(self):
        request = SimpleNamespace(
            headers={"origin": "https://test", "host": "test", "x-whodunit": "board"}
        )
        with (
            patch.object(server, "READONLY", False),
            patch.object(server, "store_url", return_value="https://shop.example"),
            patch.object(server, "inspect_page") as inspect,
            patch.object(server, "launch") as launch,
        ):
            server.website(request, server.Website(url="https://shop.example.other/"))
            launch.assert_not_called()
            inspect.assert_called_once()
            server.website(request, server.Website(url="https://shop.example/"))
            launch.assert_called_once()
            self.assertTrue(launch.call_args.kwargs["fresh"])
