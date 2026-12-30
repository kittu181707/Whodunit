<?php
/**
 * Plugin Name: Paper House storefront
 * Version: 1.0.0
 * Description: An illustrated stationery window for a private WooCommerce demonstration.
 */
defined('ABSPATH') || exit;

// Keep the lab on loopback. Only use a host the operator explicitly paired.
$shop_host = get_option('paper_house_hostname');
if ($shop_host && $shop_host === ($_SERVER['HTTP_HOST'] ?? '')) {
    $_SERVER['HTTPS'] = 'on';
    foreach (['home','siteurl'] as $key) {
        add_filter('option_'.$key, static fn($url) => 'https://'.$shop_host);
    }
}
add_action('template_redirect', static function() {
    if (!is_front_page() || !function_exists('WC') || !WC()->cart) return;
    $items=wc_get_products(['status'=>'publish','limit'=>-1,'orderby'=>'date','order'=>'DESC']);
    $items=array_values(array_filter($items, static fn($p) => $p->is_visible()));
    $count=WC()->cart->get_cart_contents_count();
    nocache_headers();
    ?><!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title><?php bloginfo('name'); ?> — Desk goods</title>
<link rel="stylesheet" href="<?=esc_url(plugins_url('shop.css',__FILE__))?>"></head>
<body><aside>PRIVATE DEMO SHOP &nbsp; ✳ &nbsp; No payments or shipments</aside>
<header><a class="brand" href="<?=esc_url(home_url('/'))?>"><span>✽</span> <?php bloginfo('name'); ?></a>
<nav><a href="#collection">Shop all</a><a href="<?=esc_url(wc_get_checkout_url())?>">Checkout</a></nav>
<a class="bag" href="<?=esc_url(wc_get_cart_url())?>">Bag &nbsp; (<?=intval($count)?>)</a></header>
<main><?php wc_print_notices(); ?>
<section><div class="copy"><small>THE STATIONERY COLLECTION</small>
<h1>Make space<br>for <em>ideas.</em></h1>
<p>Paper, ink and little desk essentials for the pleasure of writing things down.</p>
<a class="cta" href="#collection">Shop the collection &nbsp; ↘</a></div>
<div class="still" aria-hidden="true"><i class="pad"></i><i class="sheet"></i><div class="book"><strong>Field<br>notes</strong><b>✳</b><span>VOL. 01</span></div><div class="pen"></div><div class="badge">✷</div></div></section>
<div id="collection"><h2>On the desk</h2><small><?=count($items)?> ITEMS</small></div>
<div class="grid">
<?php foreach ($items as $i=>$item):
 $url=get_permalink($item->get_id());
 $id=$item->get_id(); ?>
<article><a href="<?=esc_url($url)?>"><div class="art">
<?php if($item->get_image_id()) echo $item->get_image('woocommerce_thumbnail');
else { ?><div class="print"><span>№ <?=sprintf('%02d',$i+1)?></span><b><?=['✽','✹','✳','✤'][$i%4]?></b><small><?=esc_html($item->get_name())?></small></div><?php } ?>
</div><div class="label"><h3><?=esc_html($item->get_name())?></h3><?=wp_kses_post($item->get_price_html())?></div></a>
<?php if($item->is_type('simple') && $item->is_purchasable() && $item->is_in_stock()): ?>
<form action="<?=esc_url(wc_get_cart_url())?>" method="post"><button name="add-to-cart" value="<?=intval($id)?>">Add to bag <span>＋</span></button></form>
<?php else: ?><a href="<?=esc_url($url)?>">View product →</a><?php endif; ?></article>
<?php endforeach; ?></div></main><footer><?php bloginfo('name'); ?> &nbsp; / &nbsp; Powered by WooCommerce</footer></body></html>
<?php exit;
}, 5);
