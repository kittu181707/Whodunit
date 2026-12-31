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
// Optional. What the owner said, as {"text","about","coupon","product"}.
$wanted = isset($args[1]) ? json_decode($args[1], true, 4, JSON_THROW_ON_ERROR) : null;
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

/** Stop with a plain reason. Never test a different coupon or product silently. */
function whodunit_explain($reason, $conclusive = true) {
    WC()->cart->empty_cart(false);
    echo wp_json_encode(['reason' => mb_substr(whodunit_text($reason), 0, 380), 'conclusive' => $conclusive]);
    exit;
}

function whodunit_says($text, $phrase) {
    return mb_strlen($phrase) > 2 &&
        preg_match('/(?<![\p{L}\p{N}_-])' . preg_quote($phrase, '/') . '(?![\p{L}\p{N}_-])/iu', $text);
}

function whodunit_notice() {
    $notices = wc_get_notices('error');
    return $notices ? whodunit_text(end($notices)['notice']) : '';
}

/** The published coupon the owner named, a code that does not exist, or nothing. */
function whodunit_named_coupon($wanted) {
    $found = '';
    // A code called "checkout" or "discount" would match almost every complaint.
    $common = ['checkout', 'coupon', 'coupons', 'discount', 'order', 'orders', 'payment', 'cart', 'code',
        'price', 'total', 'guest', 'customers', 'customer', 'the', 'shop', 'store', 'free', 'off', 'sale'];
    foreach (get_posts(['post_type' => 'shop_coupon', 'post_status' => 'publish', 'numberposts' => -1,
        'fields' => 'ids']) as $id) {
        $code = (new WC_Coupon($id))->get_code();
        $asked = $wanted['coupon'] && wc_strtolower($code) === wc_strtolower($wanted['coupon']);
        if ($asked) {
            return $code;
        }
        if (!in_array(wc_strtolower($code), $common, true) && whodunit_says($wanted['text'], $code) &&
            mb_strlen($code) > mb_strlen($found)) {
            $found = $code;
        }
    }
    if (!$wanted['coupon']) {
        return $found;
    }
    whodunit_explain("There is no published coupon called {$wanted['coupon']} in the latest backup.");
}

/** Coupon settings that make WooCommerce refuse it, whatever the plugins do. */
function whodunit_check_coupon($code, $shown) {
    $coupon = new WC_Coupon($code);
    if (!wc_coupons_enabled()) {
        whodunit_explain("Coupons are turned off in the store settings, so $shown cannot be used.");
    }
    $expires = $coupon->get_date_expires();
    if ($expires && $expires->getTimestamp() < time()) {
        whodunit_explain("Coupon $shown expired on " . $expires->date('j F Y') . '.');
    }
    if ($coupon->get_usage_limit() && $coupon->get_usage_count() >= $coupon->get_usage_limit()) {
        whodunit_explain("Coupon $shown has reached its limit of {$coupon->get_usage_limit()} uses.");
    }
    if ($coupon->get_email_restrictions()) {
        whodunit_explain("Coupon $shown only works for specific email addresses. The lab guest is not one of them.", false);
    }
}

/** Products the owner named. An empty list means no product was named. */
function whodunit_named_products($wanted) {
    $exact = [];
    foreach (get_posts(['post_type' => 'product', 'numberposts' => -1, 'fields' => 'ids',
        'post_status' => ['publish', 'draft', 'pending', 'private']]) as $id) {
        $name = whodunit_text(get_the_title($id));
        if ($wanted['product']) {
            if (wc_strtolower(trim($name)) === wc_strtolower(trim($wanted['product']))) {
                $exact[mb_strlen($name)][] = $id;
            }
        } elseif (whodunit_says($wanted['text'], $name)) {
            $exact[mb_strlen($name)][] = $id;
        }
    }
    if ($wanted['product'] && !$exact) {
        whodunit_explain("No product matched “{$wanted['product']}” in the latest backup. Check the exact product name.", false);
    }
    krsort($exact);
    // A draft of the same product cannot be the guest's target.
    $matches = $exact ? reset($exact) : [];
    $published = array_values(array_filter($matches, fn($id) => get_post_status($id) === 'publish'));
    if ($published) {
        $matches = $published;
    }
    if (count($matches) > 1) {
        whodunit_explain("More than one product matched. Choose a single, uniquely named item.", false);
    }
    return $matches;
}

/** Named products that a guest can buy now. Explains the first problem if there are none. */
function whodunit_check_products($ids) {
    $usable = [];
    $problem = '';
    foreach ($ids as $id) {
        $product = wc_get_product($id);
        $name = whodunit_text($product->get_name());
        if ($product->get_status() !== 'publish') {
            $problem = $problem ?: "$name is not published, so customers cannot buy it.";
        } elseif (!$product->is_in_stock() || !$product->has_enough_stock(1)) {
            $problem = $problem ?: "$name is out of stock in the latest backup.";
        } elseif (!$product->is_purchasable()) {
            $problem = $problem ?: "$name cannot be purchased. Check that it has a price.";
        } else {
            $usable[] = $id;
        }
    }
    if (!$usable) {
        whodunit_explain($problem);
    }
    return $usable;
}

function whodunit_select_item($cart, $codes, $only = []) {
    $fallback = null;
    foreach (whodunit_items() as $product) {
        if ($only && !in_array($product->get_parent_id() ?: $product->get_id(), $only, true)) {
            continue;
        }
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

if ($wanted === null) {
    $selection = whodunit_select_item($cart, $codes);
    $cart->empty_cart(false);
    echo wp_json_encode($selection);
    return;
}

$products = whodunit_named_products($wanted);
$code = whodunit_named_coupon($wanted);
if ($code) {
    // Codes are stored in lower case. Repeat the owner's own spelling.
    $shown = $wanted['coupon'] && wc_strtolower($wanted['coupon']) === wc_strtolower($code) ? $wanted['coupon'] : $code;
    whodunit_check_coupon($code, $shown);
    $codes = [$code];
} elseif ($wanted['about'] === 'coupon' && !wc_coupons_enabled()) {
    whodunit_explain('Coupons are turned off in the store settings.');
}
$only = $products ? whodunit_check_products($products) : [];
$selection = whodunit_select_item($cart, $codes, $only);
if ($code && (!$selection || $selection['coupon'] === null)) {
    // Ask WooCommerce itself why, using the named product or the last one tried.
    if ($selection) {
        $cart->empty_cart(false);
        $cart->add_to_cart($selection['product'], 1);
        wc_clear_notices();
        $cart->apply_coupon($code);
    }
    $why = whodunit_notice();
    whodunit_explain("Coupon $shown gives no discount on " .
        ($only && $selection ? "one {$selection['name']}" : 'a single item') . ' in a guest cart.' .
        ($why ? ' WooCommerce says: ' . $why : ' Check its amount and product rules.'), false);
}
if ($only && !$selection) {
    whodunit_explain('A guest could not add ' . whodunit_text(get_the_title($only[0])) . ' to the cart. ' .
        whodunit_notice(), false);
}
$cart->empty_cart(false);
echo wp_json_encode([
    'selection' => $selection,
    'named' => ['coupon' => (bool) $code, 'product' => (bool) $only],
]);
