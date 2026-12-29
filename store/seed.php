<?php
if (parse_url(home_url(), PHP_URL_HOST) !== '127.0.0.1') WP_CLI::error('Demo sites only.');
update_option('blogname', 'Paper Trail Supply');
update_option('woocommerce_enable_coupons', 'yes');
update_option('woocommerce_calc_taxes', 'no');
foreach (WC()->payment_gateways()->payment_gateways() as $gateway) {
    $gateway->update_option('enabled', $gateway->id === 'cod' ? 'yes' : 'no');
}
$ids = [wc_get_product_id_by_sku('whodunit-smoke')];
foreach (['Brass bookmark' => 8, 'Ink refill' => 6, 'Desk calendar' => 18] as $name => $price) {
    $sku = sanitize_title($name);
    $item = new WC_Product_Simple(wc_get_product_id_by_sku($sku));
    $item->set_name($name);
    $item->set_sku($sku);
    $item->set_regular_price($price);
    $item->set_virtual(true);
    $item->set_status('publish');
    $ids[] = $item->save();
}
$c = new WC_Coupon('SAVE10');
$c->set_code('SAVE10');
$c->set_discount_type('percent');
$c->set_amount(10);
$c->save();
foreach (['Mira', 'Ravi', 'Sam'] as $i=>$name) {
    $email = strtolower($name).'@example.invalid';
    $customer = email_exists($email) ?: wc_create_new_customer($email);
    if (is_wp_error($customer)) WP_CLI::error('Could not seed customer');
    if (!wc_get_orders(['customer_id' => $customer,'limit' => 1])) {
        $order = wc_create_order(['customer_id'=>$customer]);
        $order->set_billing_email($email);
        $order->set_billing_first_name($name);
        $order->add_product(wc_get_product($ids[$i+1]), 1);
        $order->set_date_created(time()-DAY_IN_SECONDS*($i+1));
        $order->set_payment_method('cod');
        $order->calculate_totals();
        $order->update_status('completed');
    }
}
WP_CLI::success(count($ids).' products, SAVE10, 3 customers, '.count(wc_get_orders(['status'=>'completed'])).' completed orders, COD only.');
