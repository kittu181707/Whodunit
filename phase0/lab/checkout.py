"""Prove that a real cart reaches WooCommerce checkout. No order is sent."""

import argparse
import base64
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent
ORIGIN = "http://127.0.0.1:8080"


def probe(screenshot=False):
    started = time.monotonic()
    fixture = json.loads((ROOT / "fixture.json").read_text())
    checkout = fixture["checkout"]
    if not checkout.startswith(ORIGIN + "/"):
        raise ValueError("Only loopback checkout is supported.")
    subprocess.run(["systemctl", "is-active", "--quiet", "whodunit-web"], check=True)
    subprocess.run(["mariadb-admin", "--silent", "ping"], check=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1360, "height": 920})
            page.set_default_timeout(25000)
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(ORIGIN + "/")
                    else route.abort()
                ),
            )
            response = page.goto(f"{ORIGIN}/?add-to-cart={int(fixture['product'])}")
            if not response or not response.ok:
                raise RuntimeError("Cart request failed.")
            response = page.goto(checkout, wait_until="domcontentloaded")
            if (
                not response
                or response.status != 200
                or urlsplit(page.url) != urlsplit(checkout)
            ):
                raise RuntimeError("Missing checkout page or unexpected redirect.")
            expect(page.locator('input[type="email"]').first).to_be_visible(
                timeout=20000
            )
            button = page.get_by_role(
                "button", name=re.compile("place order", re.IGNORECASE)
            )
            expect(button).to_be_visible(timeout=20000)
            product = page.locator(".wc-block-components-product-name").first
            expect(product).to_be_visible()
            expect(product).to_have_text(re.compile(r"\S"))
            expect(
                page.get_by_text("Cash on delivery", exact=True).first
            ).to_be_visible()
            print(
                json.dumps(
                    {
                        "status": response.status,
                        "title": page.title(),
                        "chromium": browser.version,
                        "product": product.inner_text(),
                        "payment": "Cash on delivery",
                        "button": button.inner_text(),
                        "elapsed_s": round(time.monotonic() - started, 2),
                    }
                )
            )
            if screenshot:
                capture = page.screenshot(full_page=True, animations="disabled")
                print("SCREENSHOT " + base64.b64encode(capture).decode("ascii"))
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", action="store_true")
    probe(parser.parse_args().screenshot)
