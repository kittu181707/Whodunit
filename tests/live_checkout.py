"""Opt-in WooCommerce browser regression, run on the agent with PYTHONPATH=.

Uses the existing lab restore and exec grants. No Box writes, store access or model.
"""

import json
import subprocess

from casebook import exclusive
from engine import LAB, PY, ROOT, RUN, load, remote, validate_result
from gateway import Box
from snapshots import diff, read_pair


def php(source):
    return remote(
        "wp",
        "--path=" + ROOT + "/site",
        "eval",
        """if (parse_url(home_url(), PHP_URL_HOST) !== '127.0.0.1') {
            throw new Exception('Loopback lab required');
        }
        """
        + source,
    ).strip()


def check(label, baseline=None):
    remote(
        PY,
        "-c",
        "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2])",
        RUN + "/config.json",
        json.dumps({"baseline": baseline}),
    )
    result = validate_result(json.loads(remote(PY, RUN + "/verify.py")), baseline)
    print(label, json.dumps(result), flush=True)
    return result


def exercise():
    # Replace the disposable catalog so no preexisting coupon can satisfy this check.
    product = php("""
        foreach (get_posts(['numberposts'=>-1, 'post_type'=>'shop_coupon', 'post_status'=>'publish']) as $c) {
            wp_update_post(['ID'=>$c->ID, 'post_status'=>'draft']);
        }
        update_option('woocommerce_enable_coupons', 'yes');
        $p=new WC_Product_Simple();
        $p->set_status('publish');
        $p->set_name('Travel & sketch folio');
        $p->set_virtual(true);
        $p->set_regular_price('37.45');
        $p->save();
        foreach (['old','used','wrong','valid'] as $kind) {
            $c=new WC_Coupon();
            $c->set_code($kind.'-'.wp_rand(1111,9999));
            $c->set_amount('4.10');
            $c->set_discount_type('fixed_product');
            if ($kind==='old') $c->set_date_expires(time()-100000);
            if ($kind==='used') { $c->set_usage_limit(1); $c->set_usage_count(1); }
            $c->set_product_ids([$kind==='wrong' ? $p->get_id()+100 : $p->get_id()]);
            $c->save();
        }
        echo $p->get_id();
    """)
    first = check("new catalog")
    assert first["outcome"] == "pass"
    assert first["selection"]["product"] == int(product)
    assert first["selection"]["coupon"].startswith("valid-")
    control = {k: first[k] for k in ("selection", "totals")}
    php(
        f"$p=wc_get_product({int(product)});$p->set_regular_price('41.22');$p->set_price('41.22');$p->save();"
    )
    drift = check("changed price", control)
    assert drift["outcome"] == "fail" and drift["step"] == "Check cart total"
    assert drift["totals"]["before"] != control["totals"]["before"]
    php("update_option('woocommerce_enable_coupons','no');")
    plain = check("checkout only")
    assert plain["outcome"] == "pass" and plain["selection"]["coupon"] is None
    assert "Apply coupon" not in plain["steps"]
    php("""foreach(wc_get_products(['limit'=>-1]) as $item){
        $item->set_stock_status('outofstock');
        $item->save();
    }""")
    assert check("no stock")["outcome"] == "unavailable"


if __name__ == "__main__":
    if LAB != "whodunit-lab" or not __debug__:
        raise SystemExit("Requires the disposable lab and enabled assertions.")
    with exclusive():
        good, current = read_pair(Box())
        good = good or current
        try:
            load(
                current,
                good,
                [c["slug"] for c in diff(good, current)],
                "checkout",
                None,
            )
            exercise()
        finally:
            subprocess.run(
                ["sprite-env", "sprite", "restore", LAB, "v1"],
                check=True,
                capture_output=True,
            )
            print("Restored isolated lab v1.")
