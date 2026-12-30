"""Exercise extra customer paths and Woo issue 50329 in a disposable lab only."""

import subprocess

from live_checkout import php

from casebook import exclusive
from engine import LAB, PY, RUN, load, remote
from gateway import Box
from snapshots import read_pair


def exercise():
    # Use the verified branch to avoid masking a different problem with a known regression.
    good, _ = read_pair(Box())
    if not good:
        raise ValueError("Need verified shop")
    load(good, good, [], "checkout", None)
    cart = php("echo wc_get_cart_url();")
    version = php("echo WC_VERSION;")
    print("WooCommerce", version, flush=True)
    outcome = remote(PY, "-c", DIAGNOSTIC, RUN, cart, BROWSE)
    print(outcome, flush=True)
    # The issue concerns a coupon bound to the guest. No email leaves loopback.
    base = php("""
        $c=new WC_Coupon();
        $c->set_code('mixed-'.wp_rand(10000,99999));
        $c->set_discount_type('percent');
        $c->set_amount(wp_rand(3,15));
        $c->set_email_restrictions(['case@example.invalid']);
        $c->save();
        echo $c->get_code();
    """)
    print(remote(PY, "-c", EMAIL, RUN, base), flush=True)
    assert "persisted quantities" in outcome


DIAGNOSTIC = """
import sys,traceback
try:
    exec(compile(sys.argv[3],'<workflow>','exec'))
except Exception as exc:
    print(type(exc).__name__,str(exc)[:450],traceback.extract_tb(exc.__traceback__)[1].lineno)
"""
BROWSE = """
import sys
sys.path.insert(0,sys.argv[1])
from verify import BASE,discover,expect,sync_playwright
cart=sys.argv[2]
assert cart.startswith(BASE+'/')
choice=discover()
assert choice
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    page=browser.new_page(service_workers='block')
    page.set_default_timeout(15000)
    page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(BASE+'/') else r.abort())
    assert page.goto(BASE+'/').ok
    item=page.locator('article').filter(has_text=choice['name']).first
    expect(item).to_be_visible()
    item.get_by_role('button',name='Add to bag').click()
    page.wait_for_load_state('networkidle')
    print('cart navigation',page.url.split('?')[0],page.title(),page.locator('input[type="number"]').count())
    expect(page.locator('.wc-block-cart-item__product').first).to_contain_text(choice['name'])
    quantity=page.locator('.wc-block-components-quantity-selector__input').first
    expect(quantity).to_have_value('1')
    for button,value in [('plus','2'),('minus','1')]:
        with page.expect_response(lambda r:'update-item' in r.url and r.request.method=='POST') as update:
            page.locator('.wc-block-components-quantity-selector__button--'+button).first.click()
        response=update.value
        print('update-item',response.status,flush=True)
        assert response.ok
        response.finished()
        expect(quantity).to_have_value(value)
        page.goto(cart,wait_until='networkidle')
        expect(quantity).to_have_value(value)
    print('Product listing, add to bag, persisted quantities 1 -> 2 -> 1 passed')
    browser.close()
"""
EMAIL = """
import sys
sys.path.insert(0,sys.argv[1])
import verify
from playwright.sync_api import sync_playwright
choice=verify.discover()
choice['coupon']=sys.argv[2]
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    for email in ['case@example.invalid','CASE@EXAMPLE.INVALID']:
        verify.GUEST['email']=email
        result={'steps':[],'totals':{}}
        page=browser.new_page(service_workers='block')
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(verify.BASE+'/') else r.abort())
        try:
            verify.checkout(page,choice,None,result)
            print('uppercase' if email.isupper() else 'lowercase','pass',result['totals'])
        except (AssertionError,verify.Error,ValueError) as e:
            print('uppercase' if email.isupper() else 'lowercase','failed or inconclusive at',result.get('step'),type(e).__name__,result['totals'])
        finally:
            page.close()
    browser.close()
"""
if __name__ == "__main__":
    if LAB != "whodunit-lab" or not __debug__:
        raise SystemExit("Requires disposable lab with assertions")
    with exclusive():
        try:
            exercise()
        finally:
            subprocess.run(
                ["sprite-env", "sprite", "restore", LAB, "v1"],
                check=True,
                capture_output=True,
            )
            print("Restored lab")
