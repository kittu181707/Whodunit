"""Run inside a freshly restored, exclusively reserved lab with login approval.
The caller must restore v1 afterward, even on failure. Never run on a store.
"""

import json
import os
import re
import secrets
import subprocess
import sys
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path.home() / "whodunit"
SITE = ROOT / "site"
BASE = "http://127.0.0.1:8080"


def wp(*args, data=None):
    return (
        subprocess.check_output(["wp", *args], cwd=SITE, input=data, timeout=65)
        .decode()
        .strip()
    )


def packages(scenario, folder):
    for group, field in (("plugins", "plugins"), ("themes", "theme")):
        base = SITE / "wp-content" / group
        (folder / group).mkdir(exist_ok=True, parents=True)
        for name, version in scenario[field].items():
            assert all(
                re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]+", part)
                for part in [name, version]
            )
            package = folder / group / (name + "." + version + ".zip")
            if package.exists():
                continue
            with zipfile.ZipFile(
                package, "x", zipfile.ZIP_DEFLATED, compresslevel=3
            ) as archive:
                for path in sorted((base / name).rglob("*")):
                    assert not path.is_symlink()
                    if path.is_file():
                        archive.write(path, path.relative_to(base).as_posix())
            print(group, name, version, package.stat().st_size, flush=True)


def exercise(host):
    if (
        not __debug__
        or Path.cwd() != ROOT / "trial"
        or not re.fullmatch(r"whodunit-lab-[a-z0-9]+\.sprites\.app", host)
        or wp("option", "get", "home") != BASE
        or json.loads(subprocess.check_output(["sprite-env", "connectors", "list"]))[
            "connections"
        ]
    ):
        raise RuntimeError("Requires the isolated disposable Fly lab")
    os.umask(0o077)
    user = "qa_" + secrets.token_hex(6)
    password = secrets.token_urlsafe(32)
    wp(
        "eval",
        """$p=json_decode(stream_get_contents(STDIN),true);
    $u=wp_create_user($p[0],$p[1],$p[0].'@example.invalid');
    if(is_wp_error($u))exit(2);
    (new WP_User($u))->set_role('administrator');
    update_option('admin_email_lifespan',time()+3600);
    update_option('woocommerce_enable_coupons','yes');
    $i=new WC_Product_Simple();$i->set_name('Trial '.wp_rand(10000,99999));$i->set_virtual(true);
    $i->set_regular_price((string)wp_rand(24,98));$i->set_status('publish');$i->save();
    $c=new WC_Coupon();$c->set_code('private-'.wp_rand(1000,9999));
    $c->set_discount_type('percent');$c->set_amount(wp_rand(5,20));$c->save();""",
        data=json.dumps([user, password]).encode(),
    )
    slug = "sample-" + secrets.token_hex(5)
    plugin = SITE / "wp-content/plugins" / slug
    plugin.mkdir()
    header = "<?php\n/* Plugin Name: " + slug + "\nVersion: "
    (plugin / "main.php").write_text(header + "1.0\n*/\n")
    wp("plugin", "activate", slug)
    wp("config", "set", "WP_HTTP_BLOCK_EXTERNAL", "true", "--raw")
    wp("config", "set", "FS_METHOD", "direct")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(service_workers="block")
        ctx.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(BASE + "/")
                else route.abort()
            ),
        )
        page = ctx.new_page()
        page.set_default_timeout(25000)
        page.goto(BASE + "/wp-login.php", wait_until="domcontentloaded")
        page.fill("#user_login", user)
        page.fill("#user_pass", password)
        page.click("#wp-submit")
        page.goto(
            BASE + "/wp-admin/plugin-install.php?tab=upload",
            wait_until="domcontentloaded",
        )
        assert "/wp-admin/" in page.url
        print("Temporary administrator signed in", flush=True)
        if (
            not page.locator("#pluginzip").is_visible()
            and page.locator(".upload-view-toggle").is_visible()
        ):
            page.locator(".upload-view-toggle").click()
        page.set_input_files("#pluginzip", "whodunit.zip")
        page.locator("#install-plugin-submit").click()
        page.wait_for_load_state("domcontentloaded")
        activation = page.locator('a[href*="action=activate"][href*="whodunit"]').first
        if not activation.count():
            print(
                "Installer",
                page.locator("#wpbody-content").inner_text()[:360],
                flush=True,
            )
        activation.click()
        assert wp("plugin", "is-active", "whodunit") == ""
        print("Exporter installed and activated in wp-admin", flush=True)
        # WordPress uses its loopback siteurl for admin. Give the export the lab's real private home.
        wp("option", "update", "home", "https://" + host)
        out = Path("reviewed")
        out.mkdir()
        for label in ("initial", "changed"):
            if label == "changed":
                (plugin / "main.php").write_text(
                    header
                    + "1.1\n*/\nadd_filter('woocommerce_coupon_is_valid','__return_false');\n"
                )
            page.goto(
                BASE + "/wp-admin/tools.php?page=whodunit-export",
                wait_until="domcontentloaded",
            )
            consent = page.locator('input[name="authorized"]')
            assert not consent.is_checked()
            consent.check()
            with page.expect_download() as download:
                page.locator("form[action*='admin-post.php'] #submit").click()
            export = out / (label + ".json")
            download.value.save_as(export)
            scenario = json.loads(export.read_bytes())
            assert scenario["origin"].rstrip("/") == "https://" + host
            assert (
                scenario["products"]
                and scenario["offers"]
                and "whodunit" not in scenario["plugins"]
            )
            assert all(
                s not in export.read_text() for s in [user, password, "private-"]
            )
            assert scenario["plugins"][slug] == ("1.0" if label == "initial" else "1.1")
            print(
                label,
                len(scenario["products"]),
                "items",
                len(scenario["offers"]),
                "rules",
                scenario["plugins"],
                flush=True,
            )
            assert scenario["format"] == 2 and scenario["software"]
            packages(scenario, out)
        browser.close()


if __name__ == "__main__":
    exercise(sys.argv[1])
