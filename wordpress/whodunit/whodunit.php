<?php
/**
 * Plugin Name: Whodunit Checkout Export
 * Description: Export a checkout scenario for a private, isolated Whodunit lab.
 * Version: 1.0.0
 */
defined('ABSPATH') || exit;

function whodunit_scenario() {
    if (!function_exists('wc_get_products') || is_multisite() || is_child_theme()) {
        throw new RuntimeException('Requires WooCommerce on a single site with a standalone theme.');
    }
    require_once ABSPATH . 'wp-admin/includes/plugin.php';
    $plugins = [];
    $active = [];
    foreach (get_plugins() as $entry => $info) {
        if ($entry === plugin_basename(__FILE__) || !is_plugin_active($entry)) continue;
        $slug = dirname($entry);
        if ('.' === $slug || isset($plugins[$slug]) || !$info['Version']) {
            throw new RuntimeException('Only versioned single-entry directory plugins are supported.');
        }
        $plugins[$slug] = $info['Version'];
        $active[] = $entry;
    }
    $products = [];
    $product_ids = wc_get_products(['type'=>'simple','status'=>'publish','return'=>'ids','limit'=>-1,'orderby'=>'ID','order'=>'DESC']);
    foreach ($product_ids as $id) {
        $p = wc_get_product($id);
        if (!$p || !$p->is_virtual() || !$p->is_purchasable() || !$p->is_in_stock()
            || !$p->is_visible() || get_post_field('post_password',$id) !== '' || $p->get_min_purchase_quantity() > 1) continue;
        $products[] = ['name'=>wp_strip_all_tags($p->get_name()),'price'=>(string)$p->get_price()];
        if (count($products) >= 20) break;
    }
    $offers = [];
    if (wc_coupons_enabled()) {
        $ids = get_posts(['post_type'=>'shop_coupon','post_status'=>'publish','numberposts'=>-1,'fields'=>'ids']);
        foreach ($ids as $id) {
            $c = new WC_Coupon($id);
            $end = $c->get_date_expires();
            if (!in_array($c->get_discount_type(),['percent','fixed_cart','fixed_product'],true) ||
                ($end && $end->getTimestamp() < time()) ||
                ($c->get_usage_limit() && $c->get_usage_count() >= $c->get_usage_limit()) ||
                $c->get_email_restrictions() || $c->get_product_ids() || $c->get_excluded_product_ids() ||
                $c->get_product_categories() || $c->get_excluded_product_categories() ||
                $c->get_exclude_sale_items() || $c->get_minimum_amount() || $c->get_maximum_amount() ||
                $c->get_usage_limit_per_user() || $c->get_free_shipping()) continue;
            // Only a general discount rule leaves the shop. Generate new codes in the lab.
            $offers[] = ['kind'=>$c->get_discount_type(),'amount'=>(string)$c->get_amount()];
            if (count($offers) >= 10) break;
        }
    }
    return ['format'=>1,'origin'=>home_url('/'),'name'=>wp_strip_all_tags(get_bloginfo('name')),
        'timestamp'=>gmdate('c'),'wordpress'=>get_bloginfo('version'),'php'=>PHP_VERSION,
        'theme'=>[get_stylesheet()=>wp_get_theme()->get('Version')],'plugins'=>$plugins,
        'active'=>array_values(array_intersect(get_option('active_plugins',[]),$active)),
        'currency'=>get_woocommerce_currency(),'products'=>$products,'offers'=>$offers];
}

add_action('admin_menu',static function(){
    add_management_page('Whodunit','Whodunit','manage_options','whodunit-export',static function(){
        if (!current_user_can('manage_options') || !current_user_can('manage_woocommerce')) wp_die('Administrator access required.');
        ?><div class="wrap"><h1>Whodunit checkout export</h1>
        <p>Download a private test scenario for your own store. Includes site URL, software versions, active plugins, up to 20 public virtual items, prices and 10 general discount rules.</p>
        <p>Review this file before sharing it with your operator. Customer records, order tables, credentials and coupon codes are excluded. Actual plugin settings and live payments are outside this replay.</p>
        <form action="<?php echo esc_url(admin_url('admin-post.php')); ?>" method="post">
        <?php wp_nonce_field('whodunit-export'); ?><input name="action" type="hidden" value="whodunit_export">
        <?php submit_button('Download checkout scenario'); ?></form></div><?php
    });
});
add_action('admin_post_whodunit_export',static function(){
    if ($_SERVER['REQUEST_METHOD'] !== 'POST' || !current_user_can('manage_options') || !current_user_can('manage_woocommerce')) wp_die('Access denied.', '', ['response'=>403]);
    check_admin_referer('whodunit-export');
    try { $scenario=whodunit_scenario(); }
    catch (RuntimeException $e) { wp_die(esc_html($e->getMessage())); }
    nocache_headers();
    header('Content-Type: application/json');
    header('Content-Disposition: attachment; filename="whodunit-scenario.json"');
    echo wp_json_encode($scenario);
    exit;
});
