import unittest

from demo.pair_host import configure


class DemoOrigin(unittest.TestCase):
    def test_private_hostname_before_wordpress(self):
        raw = b"<?php\nrequire_once 'wp-settings.php';"
        new = configure("example-shop.sprites.app", raw)
        self.assertTrue(new.endswith(raw[5:]))
        self.assertIn(b"PHP_SAPI !== 'cli'", new)
        self.assertIn(b"=== 'example-shop.sprites.app'", new)
        self.assertLess(new.index(b"WP_SITEURL"), new.index(b"wp-settings.php"))
        with self.assertRaises(ValueError):
            configure("example-shop.sprites.app", new)

    def test_no_arbitrary_hosts(self):
        for value in [
            "localhost",
            "shop.sprites.app/other",
            "example.org",
            "bad'.sprites.app",
        ]:
            with self.assertRaises(ValueError):
                configure(value, b"<?php")
