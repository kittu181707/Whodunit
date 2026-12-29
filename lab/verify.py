"""Runs inside the isolated lab only. Never execute store code on the agent."""

import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8080"
SIZE = {"width": 1280, "height": 860}


def verify(kind):
    fixture = json.loads((HERE.parent / "fixture.json").read_text())
    check = fixture["checkout"]
    assert check.startswith(BASE + "/")
    result = {"test": kind, "steps": [], "outcome": "error"}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport=SIZE,
            record_video_dir=str(HERE),
            record_video_size=SIZE,
            service_workers="block",
        )
        page = ctx.new_page()
        page.set_default_timeout(12000)
        page.route(
            "**/*",
            lambda r: (
                r.continue_() if r.request.url.startswith(BASE + "/") else r.abort()
            ),
        )

        def step(name):
            result["step"] = name

        def done():
            result["steps"].append(result["step"])

        try:
            step("Add to cart")
            r = page.goto(f"{BASE}/?add-to-cart={int(fixture['product'])}")
            assert r and r.ok
            r = page.goto(check, wait_until="domcontentloaded")
            assert r and r.ok
            expect(page.locator("#email")).to_be_visible(timeout=18000)
            expect(page.get_by_text("Lab notebook", exact=True).first).to_be_visible()
            total = page.locator(
                ".wc-block-components-totals-footer-item .wc-block-components-totals-item__value"
            ).last
            expect(total).to_have_text("$12.00")
            done()
            step("Apply SAVE10")
            page.get_by_text(re.compile("^Add coupons?$", re.IGNORECASE)).first.click()
            page.locator(
                "input.wc-block-components-totals-coupon__input, .wc-block-components-totals-coupon input"
            ).first.fill("SAVE10")
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(page.get_by_text("save10", exact=True).first).to_be_visible(
                timeout=12000
            )
            done()
            step("Check total")
            expect(total).to_have_text("$10.80", timeout=12000)
            result["total"] = total.inner_text()
            done()
            step("Guest details")
            for field, value in {
                "email": "case@example.invalid",
                "billing-first_name": "Jo",
                "billing-last_name": "Test",
                "billing-address_1": "10 Paper Street",
                "billing-city": "Oakland",
                "billing-postcode": "94607",
            }.items():
                page.locator("#" + field).fill(value)
            page.locator("#billing-postcode").press("Tab")
            expect(
                page.get_by_text("Cash on delivery", exact=True).first
            ).to_be_visible()
            expect(total).to_have_text("$10.80")
            done()
            step("Place order")
            page.get_by_role(
                "button", name=re.compile("^Place order$", re.IGNORECASE)
            ).click()
            expect(
                page.get_by_text(
                    re.compile("your order has been received", re.IGNORECASE)
                ).first
            ).to_be_visible(timeout=20000)
            assert "order-received" in page.url
            expect(page.get_by_text("$10.80", exact=True).first).to_be_visible()
            if kind == "coupon":
                expect(page.locator("body")).to_contain_text(
                    re.compile(r"Discount:\s*[-–−]\s*\$1\.20", re.IGNORECASE),
                    use_inner_text=True,
                )
            done()
            result["outcome"] = "pass"
        except (AssertionError, Error) as e:
            result["outcome"] = "fail"
            if isinstance(e, Error) and ("net::ERR_" in str(e) or page.is_closed()):
                result["outcome"] = "error"
            # Short diagnostics stay in the lab. No raw page content goes to the model.
            (HERE / "debug.txt").write_text(
                str(e)[:500] + "\n" + page.locator("body").inner_text()[-600:]
            )
        finally:
            page.screenshot(path=HERE / "checkout.png", animations="disabled")
            video = page.video
            ctx.close()
            video.save_as(HERE / "checkout.webm")
            browser.close()
    proc = subprocess.run(
        [
            "journalctl",
            "-u",
            "whodunit-web",
            "--no-pager",
            "--since",
            "@" + str(int((HERE / "started").stat().st_mtime)),
            "-o",
            "cat",
        ],
        capture_output=True,
        check=True,
    )
    errors = [
        s
        for s in proc.stdout.decode(errors="replace").splitlines()
        if re.search(
            "PHP (Fatal|Warning|Notice|Parse|Deprecated|Error)", s, re.IGNORECASE
        )
    ]
    (HERE / "php.log").write_text("\n".join(errors)[-64000:])
    print(json.dumps(result))


if __name__ == "__main__":
    verify(json.loads((HERE / "config.json").read_text())["kind"])
