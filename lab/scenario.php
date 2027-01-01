<?php
// Invoked only on the checkpoint copy. No database archive or merchant credentials.
// Physical products ship free, so the browser also tests the delivery address.
if (!defined('WP_CLI') || !WP_CLI || home_url() !== 'http://127.0.0.1:8080') throw new RuntimeException('Loopback lab required');
$scenario = json_decode(file_get_contents(dirname(ABSPATH).'/trial/scenario.json'),true,32,JSON_THROW_ON_ERROR);
update_option('blogname',$scenario['name']);
update_option('woocommerce_currency',$scenario['currency']);
update_option('woocommerce_enable_coupons',$scenario['offers']?'yes':'no');
foreach (wc_get_products(['return'=>'ids','limit'=>-1]) as $id) wp_update_post(['ID'=>$id,'post_status'=>'draft']);
foreach (get_posts(['post_type'=>'shop_coupon','numberposts'=>-1,'fields'=>'ids']) as $id) wp_update_post(['ID'=>$id,'post_status'=>'draft']);
foreach (array_reverse($scenario['products']) as $row) {
    $item = new WC_Product_Simple();
    $item->set_name($row['name']);
    $item->set_regular_price($row['price']);
    $item->set_virtual($row['virtual']);
    $item->set_status('publish');
    $item->save();
}
if ('classic' === ($scenario['checkout'] ?? '')) {
    wp_update_post(['ID' => wc_get_page_id('checkout'), 'post_content' => '[woocommerce_checkout]']);
}
foreach ($scenario['offers'] as $i=>$row) {
    $c = new WC_Coupon();
    $c->set_code('lab-'.substr(hash('sha256', wp_json_encode([$i,$row])),0,12));
    $c->set_discount_type($row['kind']);
    $c->set_amount($row['amount']);
    $c->save();
}
if (in_array(false, array_column($scenario['products'], 'virtual'), true)) {
    (new WC_Shipping_Zone(0))->add_shipping_method('free_shipping');
}
