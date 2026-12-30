"""Observe a new scheduled incident in a private browser context via a local Fly relay.
Does not edit a schedule, stage a failure or approve a change.
"""

import argparse
import json
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Error, expect, sync_playwright


def observe(port, output, channel):
    origin = f"http://127.0.0.1:{port}"
    output.mkdir(parents=True, exist_ok=False)
    with (
        sync_playwright() as pw,
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile,
    ):
        context = pw.chromium.launch_persistent_context(profile, channel=channel)
        try:
            context.grant_permissions(["notifications"], origin=origin)
            page = context.new_page()
            page.set_default_timeout(30000)
            events = []
            page.on("pageerror", lambda exc: events.append(str(exc)))
            page.goto(origin)
            initial = page.request.get(
                origin + "/api/board", max_retries=5, headers={"Connection": "close"}
            ).json()
            old = (initial["patrol"] or {}).get("id")
            assert not initial["readonly"] and not initial["busy"]
            assert initial["health"]["state"] == "Checkout passed"
            page.locator("#bell").click()
            page.locator("#alerts").click()
            expect(page.locator("#alerts")).to_have_text("Mute browser alerts")
            page.locator("#notifications .x").click()
            print("Listening for new patrol", old, flush=True)
            (output / "ready").touch()
            deadline = time.monotonic() + 1000
            last = None
            while time.monotonic() < deadline:
                page.wait_for_timeout(4000)
                try:
                    reply = page.request.get(
                        origin + "/api/board",
                        max_retries=5,
                        headers={"Connection": "close"},
                    )
                except Error as exc:
                    if "ECONNRESET" in str(exc) or "Timeout" in str(exc):
                        continue
                    raise
                if not reply.ok:
                    continue
                board = reply.json()
                c = board["patrol"]
                if not c or c["id"] == old:
                    continue
                if last != c["stage"]:
                    print(
                        "Patrol",
                        c["id"],
                        c["stage"],
                        board["health"]["state"],
                        flush=True,
                    )
                    last = c["stage"]
                if c["stage"] in ("Interrupted", "Archive pending"):
                    raise RuntimeError("Check the agent journal")
                if c["stage"] != "Complete":
                    continue
                assert c["source"] == "nightly" and c["opened"] and c["archived"]
                assert (
                    board["health"]["state"] == "Checkout failed"
                    and board["health"]["alert"] == c["id"]
                )
                page.wait_for_function(
                    "id=>localStorage.getItem('alert-seen')===id",
                    arg=c["id"],
                    timeout=60000,
                )
                expect(page.locator("#condition")).to_have_text("Checkout failed")
                page.locator("#patrol").click()
                assert page.url.endswith("#" + c["id"])
                page.screenshot(path=output / "patrol.png", full_page=True)
                print(
                    "Browser received Notification.show for",
                    c["id"],
                    c["verdict"],
                    "evidence",
                    len(c["evidence"]),
                    "errors",
                    events,
                    flush=True,
                )
                assert not events
                (output / "case.json").write_text(
                    json.dumps(c, indent=2), encoding="utf-8"
                )
                return
            raise TimeoutError("No new completed patrol")
        finally:
            context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--channel", default="chrome")
    options = parser.parse_args()
    observe(options.port, options.out, options.channel)
