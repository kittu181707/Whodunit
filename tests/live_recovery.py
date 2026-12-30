"""Disposable WooCommerce regression harness. No owner decision, store connection or Box."""

import json
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

from lab.trees import tree_digest
from snapshots import unpack
from store.backup import archive, dump, run, settings
from store.maintenance import order_proof, table_guard
from store.repair import (
    change,
    digest,
    ensure_safe,
    fingerprint,
    finish,
    guarded_finish,
    live,
    swap,
)

SITE = Path.home() / "whodunit/site"


def wp(*args):
    return subprocess.check_output(["wp", *args], cwd=SITE, timeout=45).decode().strip()


def browser(expected):
    Path("config.json").write_text(json.dumps({"baseline": expected}))
    Path("started").touch()
    result = json.loads(
        subprocess.check_output([sys.executable, "verify.py"], timeout=100)
    )
    print(result["outcome"], result["step"], result["totals"], flush=True)
    return result


def orders():
    return json.loads(
        wp("eval", "echo wp_json_encode(wc_get_orders(['limit'=>-1,'return'=>'ids']));")
    )


def crash_at_exchange(active, standby):
    swap(active, standby)
    # Force the worst window, between exchanging files and persisting the next phase.
    os.kill(os.getpid(), signal.SIGKILL)


def interruption_matrix(plugin, folder, plan):
    before = order_proof()
    assert before["count"] > 0
    with table_guard() as held:
        snapshot = dump()
        writer = subprocess.run(
            [
                "mariadb",
                "whodunit",
                "-e",
                "SET lock_wait_timeout=1; UPDATE wp_options SET option_value=option_value WHERE option_name='home'",
            ],
            capture_output=True,
            check=False,
            timeout=8,
        )
        assert writer.returncode and b"1205" in writer.stderr, writer.stderr
        held()
    print("Blocked concurrent lab writer", before["count"], "orders", flush=True)
    for point in ("before", "after", "awaiting", "recovering"):
        record = {"phase": "pending", "plan": plan}
        pid = os.fork()
        if pid == 0:

            def interrupt(*_):
                os.kill(os.getpid(), signal.SIGKILL)

            exchange = {"before": interrupt, "after": crash_at_exchange}.get(
                point, swap
            )
            change(
                folder, record, plugin, digest(plan), lambda: plan["state"], exchange
            )
            if point == "recovering":
                finish(folder, record, plugin, False, crash_at_exchange)
            interrupt()
            os._exit(2)
        _, status = os.waitpid(pid, 0)
        assert os.waitstatus_to_exitcode(status) == -signal.SIGKILL
        journal = json.loads((folder / "state.json").read_text())
        phase = journal["phase"]
        assert journal["approval"] == digest(plan)
        with table_guard():
            assert order_proof() == before and dump() == snapshot
            finish(folder, journal, plugin, False)
            assert (
                fingerprint(plugin) == plan["broken"]
                and order_proof() == before
                and dump() == snapshot
            )
        print(
            "SIGKILL",
            point,
            phase,
            journal["phase"],
            "order digest and full dump unchanged",
            flush=True,
        )


def locked_recovery(plugin, folder):
    # Only scratch files. No operator entry point or connector on this lab.
    original = live()
    alt = folder / "alternate"
    files = unpack(archive(settings(run)[0]))
    files[(plugin / "main.php").relative_to(SITE).as_posix()] = (
        alt / "main.php"
    ).read_bytes()
    plan = {
        "broken": fingerprint(plugin),
        "repair": fingerprint(alt),
        "created": time.time(),
        "expires": time.time() + 300,
        "state": original,
        "repaired_software": tree_digest(sorted(files.items())),
    }
    record = {"phase": "pending", "plan": plan}
    with table_guard() as held:

        def inspect():
            state = live()
            held()
            return state

        change(folder, record, plugin, digest(plan), inspect)
        ensure_safe(record, plugin, live())
    # Simulate an interruption before the post-check. The lab uses the same
    # database lock, without invoking the store-only deployment gate.
    with patch("store.repair.freeze", table_guard):
        guarded_finish(folder, record, plugin, False)
    assert live() == original and record["phase"] == "original files restored"
    assert (
        record["preserved_orders"] == original["orders"]["count"]
        and record["database_unchanged"]
    )
    print(
        "Locked recovery matched runtime, all software, schema, SQL and",
        record["preserved_orders"],
        "orders",
        flush=True,
    )


def exercise(crash=False):
    if (
        Path.cwd() != SITE.parent / "trial"
        or wp("option", "get", "home") != "http://127.0.0.1:8080"
        or not __debug__
    ):
        raise SystemExit("Requires a disposable checkpoint with no store access")
    connectors = json.loads(
        subprocess.check_output(["sprite-env", "connectors", "list"])
    )
    if connectors["connections"]:
        raise SystemExit("Unexpected connectors")
    slug = "trial-" + secrets.token_hex(4)
    plugin = SITE / "wp-content/plugins" / slug
    folder = Path("journal")
    alt = folder / "alternate"
    plugin.mkdir()
    alt.mkdir(parents=True)
    header = "<?php\n/* Plugin Name: " + slug + "\nVersion: "
    (plugin / "main.php").write_text(header + "2.0\n*/\n")
    wp("plugin", "activate", slug)
    wp(
        "eval",
        """update_option('woocommerce_enable_coupons','yes');
        $c=new WC_Coupon();$c->set_code('test-'.wp_rand(10000,99999));$c->set_amount(10);
        $c->set_discount_type('percent');$c->save();""",
    )
    control = browser(None)
    assert control["outcome"] == "pass" and control["selection"]["coupon"]
    cart = {k: control[k] for k in ("selection", "totals")}
    first = orders()
    assert first
    (alt / "main.php").write_text(
        header + "1.0\n*/\nadd_filter('woocommerce_coupon_is_valid','__return_false');"
    )
    assert slug + "/main.php" in json.loads(
        wp("option", "get", "active_plugins", "--format=json")
    )
    print("Before exchange", wp("plugin", "get", slug, "--field=version"), flush=True)
    plan = {
        "broken": fingerprint(plugin),
        "repair": fingerprint(alt),
        "state": first,
        "created": time.time(),
        "expires": time.time() + 240,
    }
    record = {"phase": "pending", "plan": plan}
    # Test-only decision against a random scratch directory on a disposable site.
    if crash:
        pid = os.fork()
        if pid == 0:
            change(folder, record, plugin, digest(plan), orders, crash_at_exchange)
            os._exit(3)
        _, status = os.waitpid(pid, 0)
        assert os.waitstatus_to_exitcode(status) == -signal.SIGKILL
        record = json.loads((folder / "state.json").read_text())
        assert record["phase"] == "switching" and record["approval"] == digest(plan)
        assert record["plan"] == plan and orders() == first
        print("Confirmed SIGKILL after exchange. Journal", record["phase"], flush=True)
    else:
        change(folder, record, plugin, digest(plan), orders)
    assert fingerprint(plugin) == plan["repair"]
    print(
        "After exchange",
        wp("plugin", "get", slug, "--field=version"),
        wp(
            "eval",
            "echo (int)has_filter('woocommerce_coupon_is_valid','__return_false');",
        ),
        flush=True,
    )
    failed = browser(cart)
    finish(folder, record, plugin, failed["outcome"] == "pass")
    assert failed["outcome"] == "fail" and failed["step"] == "Apply coupon"
    assert (
        record["phase"] == "original files restored"
        and fingerprint(plugin) == plan["broken"]
    )
    assert set(first) <= set(orders())
    for _ in range(2):
        check = browser(cart)
        assert check["outcome"] == "pass" and check["totals"] == control["totals"]
    assert set(first) <= set(orders())
    if crash:
        interruption_matrix(plugin, folder, plan)
        locked_recovery(plugin, folder)
    print(
        "Verified isolated failure recovery, pre-existing lab orders retained",
        len(first),
    )


if __name__ == "__main__":
    exercise("--crash" in sys.argv)
