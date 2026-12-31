"""Play one pinned cart inside the disposable lab. The browser alone judges the result."""

import json
import re
import subprocess
from pathlib import Path

from measure import BASE, checked_choice, checked_totals, observe
from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
SIZE = {"width": 1280, "height": 860}
GUEST = {
    "email": "case@example.invalid",
    "first_name": "Jo",
    "last_name": "Test",
    "address_1": "10 Paper Street",
    "city": "Oakland",
    "postcode": "94607",
}


def lookup(wanted=None):
    """Ask WooCommerce for a cart, honoring any coupon or product the owner named."""
    command = ["wp", "eval-file", str(HERE / "catalog.php"), GUEST["email"]]
    if wanted:
        command.append(json.dumps(wanted))
    data = subprocess.check_output(command, cwd=HERE.parent / "site", timeout=45)
    answer = json.loads(data)
    return answer if wanted else {"selection": answer}


def discover():
    choice = lookup()["selection"]
    return checked_choice(choice) if choice is not None else None


def guest(page, shipping):
    page.locator("#email").fill(GUEST["email"])
    prefix = "shipping-" if shipping else "billing-"
    for field, value in GUEST.items():
        if field != "email":
            page.locator("#" + prefix + field).fill(value)
    page.locator("#" + prefix + "postcode").press("Tab")
    # Wait for WooCommerce to recalculate taxes and shipping before measuring.
    expect(page.get_by_text("Cash on delivery", exact=True).first).to_be_visible()
    methods = page.locator('input[name="radio-control-wc-payment-method-options"]')
    if methods.count():
        cod = page.locator(
            'input[name="radio-control-wc-payment-method-options"][value="cod"]'
        )
        cod.check()
        expect(cod).to_be_checked()
    page.wait_for_load_state("networkidle")


def checkout(page, choice, expected, result):
    values = result["totals"]

    def done():
        result["steps"].append(result["step"])

    result["step"] = "Add to cart"
    r = page.goto(f"{BASE}/?add-to-cart={choice['product']}")
    assert r and r.ok
    r = page.goto(choice["checkout"], wait_until="domcontentloaded")
    assert r and r.ok
    expect(page.locator("#email")).to_be_visible(timeout=18000)
    expect(page.locator(".wc-block-components-product-name").first).to_contain_text(
        choice["name"]
    )
    footer = page.locator(
        ".wc-block-components-totals-footer-item .wc-block-components-totals-item__value"
    ).last
    expect(footer).to_be_visible()
    done()

    result["step"] = "Guest details"
    guest(page, choice["shipping"])
    done()

    result["step"] = "Check cart total"
    observe(values, "before", footer.inner_text(), expected)
    done()

    if choice["coupon"]:
        result["step"] = "Apply coupon"
        page.get_by_text(re.compile("^Add coupons?$", re.IGNORECASE)).first.click()
        page.locator(".wc-block-components-totals-coupon input").first.fill(
            choice["coupon"]
        )
        page.get_by_role("button", name="Apply", exact=True).click()
        pattern = re.compile("^" + re.escape(choice["coupon"]) + "$", re.IGNORECASE)
        expect(page.get_by_text(pattern).first).to_be_visible(timeout=12000)
        page.wait_for_load_state("networkidle")
        done()

    result["step"] = "Check total"
    observe(values, "total", footer.inner_text(), expected)
    result["total"] = values["total"]
    if choice["coupon"] and values["total"] == values["before"]:
        raise AssertionError("Coupon had no effect")
    done()

    result["step"] = "Place order"
    page.get_by_role("button", name=re.compile("^Place order$", re.IGNORECASE)).click()
    expect(
        page.get_by_text(
            re.compile("your order has been received", re.IGNORECASE)
        ).first
    ).to_be_visible(timeout=20000)
    assert "order-received" in page.url
    # The line-item price can equal an expected amount even when the order total is wrong.
    rows = page.locator("table tfoot tr")

    def receipt(label):
        row = rows.filter(
            has_text=re.compile(r"^\s*" + label + r"\s*:", re.IGNORECASE)
        ).first
        return row.locator("td").last.inner_text()

    observe(values, "receipt", receipt("Total"), expected)
    if choice["coupon"]:
        observe(values, "discount", receipt("Discount"), expected)
    checked_totals(choice, values)
    done()


def verify(config):
    baseline = config.get("baseline")
    found = (
        {"selection": baseline["selection"]}
        if baseline
        else lookup(config.get("wanted"))
    )
    if "reason" in found:
        print(
            json.dumps(
                {
                    "outcome": "explained",
                    "step": "Select product",
                    "steps": [],
                    "reason": found["reason"],
                    "conclusive": found["conclusive"],
                }
            )
        )
        return
    choice = found["selection"] and checked_choice(found["selection"])
    if not choice:
        print(
            json.dumps(
                {"outcome": "unavailable", "step": "Select product", "steps": []}
            )
        )
        return
    # A failed control pins the cart only. It supplies no expected totals.
    expected = (
        checked_totals(choice, baseline["totals"])
        if baseline and "totals" in baseline
        else None
    )
    result = {"selection": choice, "steps": [], "outcome": "error", "totals": {}}
    if "named" in found:
        result["named"] = found["named"]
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
        try:
            checkout(page, choice, expected, result)
            result["outcome"] = "pass"
        except (AssertionError, Error, ValueError) as e:
            result["outcome"] = "fail"
            if isinstance(e, Error) and ("net::ERR_" in str(e) or page.is_closed()):
                result["outcome"] = "error"
            (HERE / "debug.txt").write_text(str(e)[:500])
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
    verify(json.loads((HERE / "config.json").read_text()))
