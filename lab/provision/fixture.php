<?php
// A single disposable cart item makes an empty-cart redirect detectable.
if (wc_get_page_id('checkout') < 1 || wc_get_page_id('cart') < 1) {
    WC_Install::create_pages();
}
update_option('woocommerce_allow_tracking', 'no');
update_option('woocommerce_coming_soon', 'no');
update_option('woocommerce_enable_guest_checkout', 'yes');
update_option('woocommerce_currency', 'USD');
update_option('woocommerce_default_country', 'US:CA');
update_option('woocommerce_cod_settings', [
    'enabled' => 'yes',
    'enable_for_virtual' => 'yes',
    'title' => 'Cash on delivery',
]);
$id = wc_get_product_id_by_sku('whodunit-smoke');
if (!$id) {
    $product = new WC_Product_Simple();
    $product->set_name('Lab notebook');
    $product->set_sku('whodunit-smoke');
    $product->set_virtual(true);
    $product->set_regular_price('12.00');
    $product->set_status('publish');
    $id = $product->save();
}
$checkout = wc_get_checkout_url();
if (!$id || wc_get_page_id('checkout') < 1 || parse_url($checkout, PHP_URL_HOST) !== '127.0.0.1') {
    WP_CLI::error('Missing test product or local checkout.');
}
$fixture = ['product' => $id, 'checkout' => $checkout];
file_put_contents(dirname(ABSPATH) . '/fixture.json', wp_json_encode($fixture));
WP_CLI::success("Smoke product $id, checkout $checkout");
