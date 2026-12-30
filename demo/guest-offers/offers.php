<?php
/**
 * Plugin Name: Guest offers
 * Version: 1.0.0
 * Description: Only restrict coupons explicitly marked as members-only.
 */
defined('ABSPATH') || exit;
add_filter('woocommerce_coupon_is_valid', static function ($valid, $coupon) {
    return $valid && (is_user_logged_in() || $coupon->get_meta('members_only') !== 'yes');
}, 10, 2);
