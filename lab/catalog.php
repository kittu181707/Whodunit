<?php
// WP-CLI, after the latest SQL has been loaded into the disposable control lab.
// WooCommerce itself evaluates stock, variation rules, expiry and cart restrictions.
if (!defined('WP_CLI') || !WP_CLI || parse_url(home_url(), PHP_URL_HOST) !== '127.0.0.1') {
    throw new RuntimeException('Expected the isolated checkout lab.');
}
if (null === WC()->cart) {
    wc_load_cart();
}
$cart = WC()->cart;

WC()->customer->set_billing_email($args[0]);
$codes = [];
if (wc_coupons_enabled()) {
    $ids = get_posts([
        'post_type' => 'shop_coupon', 'post_status' => 'publish', 'numberposts' => -1,
        'orderby' => 'ID', 'order' => 'ASC', 'fields' => 'ids',
    ]);
    foreach ($ids as $id) {
        $coupon = new WC_Coupon($id);
        $expires = $coupon->get_date_expires();
        if (($expires && $expires->getTimestamp() < time()) ||
            ($coupon->get_usage_limit() && $coupon->get_usage_count() >= $coupon->get_usage_limit()) ||
            $coupon->get_email_restrictions() || !$coupon->get_code()) {
            continue;
        }
        $codes[] = $coupon->get_code();
    }
}

function whodunit_text($value) {
    return html_entity_decode(wp_strip_all_tags($value, true), ENT_QUOTES | ENT_HTML5, 'UTF-8');
}

function whodunit_items() {
    $page = 1;
    do {
        $batch = wc_get_products([
            'status' => 'publish', 'type' => ['simple','variable'], 'limit' => 50,
            'page' => $page++, 'orderby' => 'ID', 'order' => 'DESC', 'paginate' => true,
        ]);
        foreach ($batch->products as $item) {
            if ($item->is_type('simple')) {
                yield $item;
                continue;
            }
            foreach ($item->get_children() as $child) {
                $variation = wc_get_product($child);
                if ($variation && !in_array('', $variation->get_variation_attributes(), true)) {
                    yield $variation;
                }
            }
        }
    } while ($page <= $batch->max_num_pages);
}

function whodunit_select_item($cart, $codes) {
    $fallback = null;
    foreach (whodunit_items() as $product) {
        if ($product->get_status() !== 'publish' || !$product->is_purchasable() ||
            !$product->is_in_stock() || !$product->has_enough_stock(1) ||
            $product->get_min_purchase_quantity() > 1 || post_password_required($product->get_id())) {
            continue;
        }
        $cart->empty_cart(false);
        wc_clear_notices();
        if (!$cart->add_to_cart($product->get_id(), 1)) {
            continue;
        }
        $cart->calculate_totals();
        $choice = [
            'product' => $product->get_id(),
            'name' => whodunit_text($product->is_type('variation') ?
                get_the_title($product->get_parent_id()) : $product->get_name()),
            'shipping' => $cart->needs_shipping(),
            'coupon' => null,
            'checkout' => wc_get_checkout_url(),
            'store' => whodunit_text(get_bloginfo('name')),
        ];
        $fallback ??= $choice;
        if (!$codes) {
            break;
        }
        foreach ($codes as $code) {
            wc_clear_notices();
            if (!$cart->apply_coupon($code)) {
                continue;
            }
            $cart->calculate_totals();
            if ($cart->get_discount_total() > 0) {
                $choice['coupon'] = $code;
                return $choice;
            }
            $cart->remove_coupon($code);
            $cart->calculate_totals();
        }
    }
    return $fallback;
}

$selection = whodunit_select_item($cart, $codes);
$cart->empty_cart(false);
echo wp_json_encode($selection);
