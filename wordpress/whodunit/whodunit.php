<?php
/**
 * Plugin Name: Whodunit Checkout Export
 * Description: Export a checkout scenario for a private, isolated Whodunit lab.
 * Version: 1.1.0
 */
defined('ABSPATH') || exit;

function whodunit_tree($path) {
    if (is_link($path) || !is_dir($path)) throw new RuntimeException('Review the software directories.');
    $files = [];
    $walk = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($path, FilesystemIterator::SKIP_DOTS), RecursiveIteratorIterator::SELF_FIRST);
    foreach ($walk as $f) {
        if ($f->isLink()) throw new RuntimeException('Linked software needs manual review.');
        if (!$f->isFile()) continue;
        $name = str_replace(DIRECTORY_SEPARATOR,'/',substr($f->getPathname(),strlen($path)+1));
        $hash = hash_file('sha256',$f->getPathname(),true);
        if (!$hash) throw new RuntimeException('Unable to read the installed software.');
        $files[$name] = $hash;
    }
    ksort($files, SORT_STRING);
    $h = hash_init('sha256');
    foreach ($files as $name=>$hash) hash_update($h,$name."\0".$hash);
    return hash_final($h);
}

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
    $proof = [];
    foreach (array_keys($plugins) as $slug) $proof['plugins/'.$slug] = whodunit_tree(WP_PLUGIN_DIR.'/'.$slug);
    $proof['themes/'.get_stylesheet()] = whodunit_tree(get_stylesheet_directory());
    return ['format'=>2,'software'=>$proof,'origin'=>home_url('/'),'name'=>wp_strip_all_tags(get_bloginfo('name')),
        'timestamp'=>gmdate('c'),'wordpress'=>get_bloginfo('version'),'php'=>PHP_VERSION,
        'theme'=>[get_stylesheet()=>wp_get_theme()->get('Version')],'plugins'=>$plugins,
        'active'=>array_values(array_intersect(get_option('active_plugins',[]),$active)),
        'currency'=>get_woocommerce_currency(),'products'=>$products,'offers'=>$offers];
}

add_action('admin_menu',static function(){
    add_management_page('Whodunit','Whodunit','manage_options','whodunit-export',static function(){
        if (!current_user_can('manage_options') || !current_user_can('manage_woocommerce')) wp_die('Administrator access required.');
        ?><div class="wrap"><h1>Test a copy of checkout</h1>
        <p>Use this tool on a staging shop you manage. Your live checkout stays unchanged.</p>
        <ol>
        <li><strong>Review what leaves this site.</strong> The file lists your homepage, store name, active software and file fingerprints, up to 20 public virtual products and 10 general coupon rules.</li>
        <li><strong>Download the file.</strong> It does not include orders, customers, account passwords, payment settings, plugin code or original coupon codes.</li>
        <li><strong>Open Whodunit → Store connection.</strong> Preview the file locally. Share it privately with your operator within one hour, together with the reviewed matching software archives.</li>
        </ol>
        <p>This tests a limited catalog on an isolated installation. It cannot authorize repairs or verify your actual orders.</p>
        <form action="<?php echo esc_url(admin_url('admin-post.php')); ?>" method="post">
        <?php wp_nonce_field('whodunit-export'); ?><input name="action" type="hidden" value="whodunit_export">
        <p><label><input type="checkbox" required name="authorized" value="yes"> I manage this staging store and authorize a private checkout export.</label></p>
        <?php submit_button('Download checkout scenario'); ?></form></div><?php
    });
});
add_action('admin_post_whodunit_export',static function(){
    if ($_SERVER['REQUEST_METHOD'] !== 'POST' || !current_user_can('manage_options') || !current_user_can('manage_woocommerce')) wp_die('Access denied.', '', ['response'=>403]);
    check_admin_referer('whodunit-export');
    if (($_POST['authorized'] ?? '') !== 'yes') wp_die('Authorize this export first.', '', ['response'=>403]);
    try { $scenario=whodunit_scenario(); }
    catch (RuntimeException $e) { wp_die(esc_html($e->getMessage())); }
    nocache_headers();
    header('Content-Type: application/json');
    header('Content-Disposition: attachment; filename="whodunit-scenario.json"');
    echo wp_json_encode($scenario);
    exit;
});
