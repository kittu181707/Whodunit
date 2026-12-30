"""Run inside the disposable v1 lab only, from ~/whodunit/trial."""

import json
import subprocess
import zipfile
from pathlib import Path

from trees import installed


def wp(*args):
    return subprocess.check_output(["wp", *args], cwd=site, timeout=40).decode().strip()


if __name__ == "__main__":
    site = Path.home() / "whodunit/site"
    if (
        Path.cwd() != site.parent / "trial"
        or wp("option", "get", "home") != "http://127.0.0.1:8080"
        or not __debug__
    ):
        raise SystemExit("Requires disposable lab")
    bridge = Path.cwd() / "whodunit.php"
    subprocess.run(["php", "-l", bridge], check=True)
    # Exercise the real WooCommerce data functions with a fresh virtual product and offer.
    src = """$item=new WC_Product_Simple();
$item->set_name('Export '.wp_rand(10000,99999));
$item->set_regular_price((string)wp_rand(30,80));
$item->set_status('publish');$item->set_virtual(true);$item->save();
$c=new WC_Coupon();$c->set_code('original-'.wp_rand(1000,9999));
$c->set_discount_type('percent');$c->set_amount(12);$c->save();
update_option('woocommerce_enable_coupons','yes');
require dirname(ABSPATH).'/trial/whodunit.php';
echo wp_json_encode(whodunit_scenario());"""
    scenario = json.loads(wp("eval", src))
    assert scenario["products"][0]["name"].startswith("Export ")
    assert scenario["offers"] and "original-" not in json.dumps(scenario)
    print(
        "Exported",
        len(scenario["products"]),
        "products and",
        len(scenario["offers"]),
        "rules",
        flush=True,
    )
    cfg = {k: scenario[k] for k in ("plugins", "wordpress", "php", "theme")}
    cfg.update(
        active=[n.split("/")[0] for n in scenario["active"]],
        scenario=True,
        reuse=installed(site),
    )
    Path("scenario.json").write_text(json.dumps(scenario))
    Path("config.json").write_text(json.dumps(cfg))
    with zipfile.ZipFile("files.zip", "w"):
        pass
    subprocess.run(["../.venv/bin/python", "load.py"], check=True)
    result = json.loads(subprocess.check_output(["../.venv/bin/python", "verify.py"]))
    print(
        "Lab", result["outcome"], result.get("step"), result.get("totals"), flush=True
    )
    assert (
        result["outcome"] == "pass"
        and result["selection"]["name"] == scenario["products"][0]["name"]
    )
    assert result["selection"]["coupon"].startswith("lab-")
