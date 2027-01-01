"""Exercise browser decisions locally with a stand-in operator and no Fly access."""

import secrets
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from ops import console
from ops.desktop import DEMO_ORG, Desktop
from store.repair import digest


def exercise(desktop=None):
    plan = {
        "case": "20260101T000000Z-" + secrets.token_hex(2),
        "slug": "sample",
        "to": "1",
        "expires": time.time() + 600,
    }
    plan["from"] = "2"
    actions = []

    def operator(a, progress):
        actions.append(a.action)
        if a.action in {"approve", "reject", "recover"}:
            assert a.value == digest(plan)
        phase = {
            "prepare": "pending",
            "approve": "verified",
            "reject": "rejected",
            "status": "awaiting check",
            "recover": "original files restored",
        }[a.action]
        return {"plan": plan, "phase": phase}

    if desktop:
        desktop.feed = {
            "state": "Checkout failed",
            "cases": [plan | {"phase": None}],
            "events": [],
        }
    with socket.socket() as sock, patch("ops.owner.main", operator):
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
        with patch.object(console, "HOST", host), sync_playwright() as pw:
            config = uvicorn.Config(
                console.create_app(
                    DEMO_ORG if desktop else "test", "unused", operator, desktop=desktop
                ),
                proxy_headers=False,
                log_level="error",
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            try:
                deadline = time.monotonic() + 10
                while not server.started:
                    if not thread.is_alive() or time.monotonic() >= deadline:
                        raise RuntimeError("Local test server unavailable")
                    time.sleep(0.02)
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 360, "height": 800})
                page.set_default_timeout(8000)
                page.goto("http://" + host + "/#" + plan["case"] + "/" + plan["slug"])
                expect(page.locator("#org")).to_contain_text(
                    DEMO_ORG if desktop else "test"
                )
                page.evaluate("document.fonts.ready")
                assert page.evaluate(
                    "document.fonts.check('14px \"Schibsted Grotesk\"')"
                )
                assert page.locator(".brand img").evaluate("el=>el.naturalWidth>0")
                phase = page.locator("#phase")
                if desktop:
                    expect(page.locator("#manual")).to_be_hidden()
                    page.locator("button.item").click()
                    expect(phase).to_have_text("pending")
                    expect(page.locator("#approve")).to_be_disabled()
                    page.locator("#confirm").check()
                    page.once("dialog", lambda d: d.dismiss())
                    page.locator("#approve").click()
                    assert actions == ["prepare"]
                    page.once("dialog", lambda d: d.accept())
                    page.locator("#approve").click()
                    expect(phase).to_have_text("verified")
                    assert actions == ["prepare", "approve"]
                    assert desktop.snapshot()["jobs"][0]["step"] == "verified"
                    page.locator("#quit").click()
                    assert desktop.stop.wait(3)
                    print(
                        "Desktop owner passed with test operator: automatic proposal, cancel, confirm, verification and quit"
                    )
                    browser.close()
                    return
                page.locator("#prepare").click()
                expect(phase).to_have_text("pending")
                expect(page.locator("#approve")).to_be_disabled()
                page.once("dialog", lambda d: d.dismiss())
                page.locator("#reject").click()
                assert actions == ["prepare"]
                page.on("dialog", lambda d: d.accept())
                page.locator("#reject").click()
                expect(phase).to_have_text("rejected")
                expect(page.locator("#approve")).to_be_hidden()
                page.locator("#prepare").click()
                expect(phase).to_have_text("pending")
                page.locator("#confirm").check()
                page.locator("#approve").click()
                expect(phase).to_have_text("verified")
                page.locator("#status").click()
                expect(phase).to_have_text("awaiting check")
                expect(page.locator("#recover")).to_be_disabled()
                page.locator("#confirm").check()
                page.locator("#recover").click()
                expect(phase).to_have_text("original files restored")
                assert actions == [
                    "prepare",
                    "reject",
                    "prepare",
                    "approve",
                    "status",
                    "recover",
                ]
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                print(
                    "Browser decisions passed with local test operator:",
                    ", ".join(actions),
                )
                browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=5)


if __name__ == "__main__":
    exercise()
    with tempfile.TemporaryDirectory() as folder:
        exercise(Desktop(Path(folder) / "test.sqlite", "unused"))
