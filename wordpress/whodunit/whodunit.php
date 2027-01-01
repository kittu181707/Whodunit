<?php
/**
 * Plugin Name: Whodunit
 * Description: Checks that customers can still buy after every plugin update, on a private copy of your shop.
 * Version: 2.1.0
 * Requires PHP: 7.4
 */
defined('ABSPATH') || exit;

// Filled in when the plugin is downloaded from a board that is waiting for this shop.
const WHODUNIT_LINK = '';
const WHODUNIT_PART = 4000000;
const WHODUNIT_LIMIT = 49000000;

/** The fingerprint the lab also computes, so both sides can prove they hold the same files. */
function whodunit_tree($path) {
    if (is_link($path) || !is_dir($path)) throw new RuntimeException('Linked plugin folders are not supported: ' . basename($path));
    $files = [];
    foreach (whodunit_files($path) as $name => $file) {
        $hash = hash_file('sha256', $file, true);
        if (!$hash) throw new RuntimeException('Unable to read ' . $name);
        $files[$name] = $hash;
    }
    ksort($files, SORT_STRING);
    $h = hash_init('sha256');
    foreach ($files as $name => $hash) hash_update($h, $name . "\0" . $hash);
    return hash_final($h);
}

function whodunit_files($path) {
    $walk = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($path, FilesystemIterator::SKIP_DOTS));
    foreach ($walk as $f) {
        if ($f->isLink()) throw new RuntimeException('Linked files are not supported: ' . $f->getFilename());
        if ($f->isFile()) yield str_replace(DIRECTORY_SEPARATOR, '/', substr($f->getPathname(), strlen($path) + 1)) => $f->getPathname();
    }
}

function whodunit_text($value, $limit) {
    $text = html_entity_decode(wp_strip_all_tags((string) $value, true), ENT_QUOTES | ENT_HTML5, 'UTF-8');
    return trim(mb_substr(preg_replace('/[@<>\x00-\x1f]/', '', $text), 0, $limit));
}

/** Everything that leaves the shop, apart from the plugin and theme files themselves. */
function whodunit_scenario() {
    if (!function_exists('wc_get_products')) throw new RuntimeException('Activate WooCommerce first.');
    if (is_multisite()) throw new RuntimeException('Multisite networks are not supported yet.');
    require_once ABSPATH . 'wp-admin/includes/plugin.php';
    $plugins = $active = $proof = [];
    foreach (get_plugins() as $entry => $info) {
        if ($entry === plugin_basename(__FILE__) || !is_plugin_active($entry)) continue;
        $slug = dirname($entry);
        if ('.' === $slug || isset($plugins[$slug]) || !$info['Version']) {
            throw new RuntimeException('This plugin needs its own folder and a version number to be tested: ' . $info['Name']);
        }
        $plugins[$slug] = $info['Version'];
        $active[] = $entry;
        $proof['plugins/' . $slug] = whodunit_tree(WP_PLUGIN_DIR . '/' . $slug);
    }
    // A child theme needs its parent.
    foreach (array_unique([get_stylesheet(), get_template()]) as $theme) $proof['themes/' . $theme] = whodunit_tree(get_theme_root($theme) . '/' . $theme);

    $products = [];
    // A size or color is sold like a simple product of the same price. Simple products come first.
    $ids = [];
    foreach (['simple', 'variation'] as $type) {
        $ids = array_merge($ids, wc_get_products(['type' => $type, 'status' => 'publish', 'return' => 'ids', 'limit' => 200, 'orderby' => 'ID', 'order' => 'DESC']));
    }
    foreach ($ids as $id) {
        $p = wc_get_product($id);
        $name = $p ? whodunit_text($p->get_name(), 200) : '';
        $listed = $p && $p->is_type('variation') ? wc_get_product($p->get_parent_id()) : $p;
        if ('' === $name || !$listed || 'publish' !== $listed->get_status() || !$p->is_purchasable() || !$p->is_in_stock() || !$listed->is_visible()
            || get_post_field('post_password', $listed->get_id()) !== '' || $p->get_min_purchase_quantity() > 1
            || (float) $p->get_price() <= 0) continue;
        $products[] = ['name' => $name, 'price' => wc_format_decimal($p->get_price()), 'virtual' => $p->is_virtual()];
        if (count($products) >= 20) break;
    }
    if (!$products) throw new RuntimeException('Add a product that is published, priced and in stock.');

    $offers = [];
    foreach (wc_coupons_enabled() ? get_posts(['post_type' => 'shop_coupon', 'post_status' => 'publish', 'numberposts' => 200, 'fields' => 'ids']) : [] as $id) {
        $c = new WC_Coupon($id);
        $end = $c->get_date_expires();
        if (!in_array($c->get_discount_type(), ['percent', 'fixed_cart', 'fixed_product'], true) || (float) $c->get_amount() <= 0
            || ($end && $end->getTimestamp() < time())
            || ($c->get_usage_limit() && $c->get_usage_count() >= $c->get_usage_limit())
            || $c->get_email_restrictions() || $c->get_product_ids() || $c->get_excluded_product_ids()
            || $c->get_product_categories() || $c->get_excluded_product_categories()
            || $c->get_exclude_sale_items() || $c->get_minimum_amount() || $c->get_maximum_amount()
            || $c->get_usage_limit_per_user() || $c->get_free_shipping()) continue;
        // Only the general rule leaves the shop. The lab makes up its own codes.
        $offers[] = ['kind' => $c->get_discount_type(), 'amount' => wc_format_decimal($c->get_amount())];
        if (count($offers) >= 10) break;
    }
    // Anything except the checkout block runs on WooCommerce's classic checkout.
    $page = wc_get_page_id('checkout');
    $classic = $page > 0 && !has_block('woocommerce/checkout', $page);
    return [
        'template' => get_template(), 'checkout' => $classic ? 'classic' : 'block',
        'format' => 3, 'software' => $proof, 'origin' => trailingslashit(strtolower(home_url())),
        'name' => whodunit_text(get_bloginfo('name'), 180) ?: 'My shop', 'timestamp' => gmdate('c'),
        'wordpress' => get_bloginfo('version'), 'php' => PHP_MAJOR_VERSION . '.' . PHP_MINOR_VERSION . '.' . PHP_RELEASE_VERSION,
        'theme' => [get_stylesheet() => wp_get_theme()->get('Version')], 'plugins' => $plugins,
        'active' => $active, 'currency' => get_woocommerce_currency(), 'products' => $products, 'offers' => $offers,
    ];
}

/** Two copies with the same fingerprint would give the same result. */
function whodunit_fingerprint($s) {
    return hash('sha256', wp_json_encode([$s['software'], $s['active'], $s['currency'], $s['products'], $s['offers'], $s['checkout']]));
}

function whodunit_link() {
    return get_option('whodunit_link', '');
}

function whodunit_parse($link) {
    return preg_match('~^(https?://[a-zA-Z0-9.:-]+)/#connect=(wd_[0-9a-f]{12}_[A-Za-z0-9_-]{43})$~', trim($link), $m) ? [$m[1], $m[2]] : null;
}

function whodunit_call($path, $args = []) {
    $link = whodunit_parse(whodunit_link());
    if (!$link) throw new RuntimeException('Connect this shop first.');
    $args['headers'] = ($args['headers'] ?? []) + ['X-Whodunit-Store' => $link[1]];
    $r = wp_remote_request($link[0] . $path, $args + ['timeout' => 90, 'redirection' => 0]);
    if (is_wp_error($r)) throw new RuntimeException('Whodunit could not be reached: ' . $r->get_error_message());
    $body = wp_remote_retrieve_body($r);
    $code = wp_remote_retrieve_response_code($r);
    if (200 !== $code) {
        $detail = json_decode($body, true)['detail'] ?? '';
        throw new RuntimeException(is_string($detail) && $detail ? $detail : 'Whodunit answered with an error. Try again.', (int) $code);
    }
    return $body;
}

/** Send one fresh copy. Returns false when nothing changed since the last one. */
function whodunit_send($reason, $complaint = '') {
    if (!class_exists('ZipArchive')) throw new RuntimeException('Ask your host to enable the PHP zip extension.');
    if (function_exists('set_time_limit')) @set_time_limit(300);
    // Scheduled runs do not load the admin helpers.
    require_once ABSPATH . 'wp-admin/includes/file.php';
    $s = whodunit_scenario();
    $print = whodunit_fingerprint($s);
    if ('' === $complaint && in_array($reason, ['daily', 'update'], true) && get_option('whodunit_sent') === $print) return false;

    $file = wp_tempnam('whodunit');
    try {
        $zip = new ZipArchive();
        if ($zip->open($file, ZipArchive::OVERWRITE) !== true) throw new RuntimeException('Unable to write a temporary file.');
        $zip->addFromString('request.json', wp_json_encode(['reason' => $reason, 'complaint' => $complaint]));
        $zip->addFromString('scenario.json', wp_json_encode($s));
        foreach (array_keys($s['software']) as $name) {
            $slug = basename($name);
            $root = (0 === strpos($name, 'plugins/') ? WP_PLUGIN_DIR : get_theme_root($slug)) . '/' . $slug;
            foreach (whodunit_files($root) as $inner => $path) $zip->addFile($path, 'wp-content/' . $name . '/' . $inner);
        }
        if (!$zip->close()) throw new RuntimeException('Unable to pack the plugin files.');
        clearstatcache();
        $size = filesize($file);
        if ($size > WHODUNIT_LIMIT) throw new RuntimeException('The active plugins and theme are too large to test (49 MB).');
        $headers = ['X-Whodunit-Upload' => bin2hex(random_bytes(16)), 'X-Whodunit-Sha256' => hash_file('sha256', $file), 'Content-Type' => 'application/octet-stream'];
        $parts = (int) ceil($size / WHODUNIT_PART);
        $in = fopen($file, 'rb');
        for ($n = 1; $n <= $parts; $n++) {
            $data = stream_get_contents($in, WHODUNIT_PART);
            whodunit_call('/api/store/copy', ['method' => 'POST', 'body' => $data, 'headers' => $headers + ['X-Whodunit-Part' => "$n/$parts"]]);
        }
        fclose($in);
    } finally {
        @unlink($file);
    }
    update_option('whodunit_sent', $print, false);
    update_option('whodunit_error', '', false);
    // Kept on this site only. An earlier version is accepted back only if it matches.
    $known = get_option('whodunit_known', []);
    foreach ($s['plugins'] as $slug => $version) $known[$slug][$version] = $s['software']['plugins/' . $slug];
    foreach ($known as $slug => $versions) $known[$slug] = array_slice($versions, -5, null, true);
    update_option('whodunit_known', $known, false);
    return true;
}

function whodunit_background($reason) {
    if (!whodunit_link()) return;
    try {
        if ('daily' === $reason) {
            // A check can be cut short on the other side. Send the same copy again.
            $s = json_decode(whodunit_call('/api/store/status', ['timeout' => 20]), true);
            if ('problem' === ($s['state'] ?? '') || 'Interrupted' === ($s['case']['stage'] ?? '')) delete_option('whodunit_sent');
        }
        whodunit_send($reason);
    }
    catch (Throwable $e) {
        update_option('whodunit_error', $e instanceof RuntimeException ? $e->getMessage() : 'Unexpected error: ' . $e->getMessage(), false);
    }
}

/** Put a tested earlier version back. The replaced files are kept until the next restore. */
function whodunit_restore($fix) {
    require_once ABSPATH . 'wp-admin/includes/file.php';
    $slug = $fix['slug'];
    $expected = get_option('whodunit_known', [])[$slug][$fix['to']] ?? null;
    $target = WP_PLUGIN_DIR . '/' . $slug;
    if (!preg_match('/^[A-Za-z0-9][A-Za-z0-9._-]*$/', $slug) || !$expected || !is_dir($target) || is_link($target)) {
        throw new RuntimeException('This site has no record of that version. Install it by hand.');
    }
    if (!wp_is_file_mod_allowed('whodunit_restore') || get_filesystem_method([], WP_PLUGIN_DIR) !== 'direct' || !WP_Filesystem()) {
        throw new RuntimeException('This host does not let plugins change files. Install the earlier version by hand.');
    }
    $work = WP_CONTENT_DIR . '/upgrade/whodunit';
    global $wp_filesystem;
    $wp_filesystem->delete($work, true);
    if (!wp_mkdir_p($work . '/new')) throw new RuntimeException('Unable to prepare the earlier version.');
    $file = $work . '/earlier.zip';
    file_put_contents($file, whodunit_call('/api/store/plugin/' . rawurlencode($fix['case'])));
    $done = unzip_file($file, $work . '/new');
    @unlink($file);
    if (is_wp_error($done) || whodunit_tree($work . '/new/' . $slug) !== $expected) {
        $wp_filesystem->delete($work, true);
        throw new RuntimeException('The earlier files do not match the ones this site had. Nothing was changed.');
    }
    if (!rename($target, $work . '/replaced-' . $slug)) throw new RuntimeException('Unable to move the current version. Nothing was changed.');
    if (!rename($work . '/new/' . $slug, $target)) {
        rename($work . '/replaced-' . $slug, $target);
        throw new RuntimeException('Unable to place the earlier version. The current one is back.');
    }
    if (function_exists('opcache_reset')) @opcache_reset();
    wp_clean_plugins_cache();
}

function whodunit_soon() {
    if (whodunit_link() && !wp_next_scheduled('whodunit_changed')) wp_schedule_single_event(time() + 60, 'whodunit_changed');
}

add_action('whodunit_changed', static function () { whodunit_background('update'); });
add_action('whodunit_daily', static function () { whodunit_background('daily'); });
add_action('upgrader_process_complete', 'whodunit_soon');
add_action('activated_plugin', 'whodunit_soon');
add_action('deactivated_plugin', 'whodunit_soon');

function whodunit_forget() {
    wp_clear_scheduled_hook('whodunit_daily');
    wp_clear_scheduled_hook('whodunit_changed');
    foreach (['link', 'sent', 'error', 'known'] as $name) delete_option('whodunit_' . $name);
}
register_deactivation_hook(__FILE__, static function () {
    wp_clear_scheduled_hook('whodunit_daily');
    wp_clear_scheduled_hook('whodunit_changed');
});
register_activation_hook(__FILE__, static function () {
    if (whodunit_link()) wp_schedule_event(time() + DAY_IN_SECONDS, 'daily', 'whodunit_daily');
});
register_uninstall_hook(__FILE__, 'whodunit_forget');

function whodunit_allowed() {
    return current_user_can('manage_options') && current_user_can('manage_woocommerce') && current_user_can('update_plugins');
}

add_filter('plugin_action_links_' . plugin_basename(__FILE__), static function ($links) {
    array_unshift($links, '<a href="' . esc_url(admin_url('tools.php?page=whodunit')) . '">' . (whodunit_link() ? 'Open' : 'Connect') . '</a>');
    return $links;
});

add_action('admin_menu', static function () {
    add_management_page('Whodunit', 'Whodunit', 'manage_options', 'whodunit', 'whodunit_page');
});

function whodunit_form($do, $label, $fields = '', $class = 'primary') {
    echo '<form method="post" action="' . esc_url(admin_url('admin-post.php')) . '">';
    wp_nonce_field('whodunit-' . $do);
    echo '<input type="hidden" name="action" value="whodunit_' . esc_attr($do) . '">' . $fields;
    submit_button($label, $class, 'submit', false);
    echo '</form>';
}

function whodunit_page() {
    if (!whodunit_allowed()) wp_die('Administrator access required.');
    echo '<div class="wrap"><h1>Whodunit</h1>';
    $note = get_transient('whodunit_note_' . get_current_user_id());
    if ($note) {
        delete_transient('whodunit_note_' . get_current_user_id());
        echo '<div class="notice notice-' . esc_attr($note[0]) . '"><p>' . esc_html($note[1]) . '</p></div>';
    }
    if (!whodunit_link()) {
        $ready = whodunit_parse(WHODUNIT_LINK);
        echo '<p style="max-width:44em">Whodunit rebuilds your shop in a private lab, buys something like a real customer, and does it again after every plugin update. If checkout breaks, it finds the plugin that did it. Your live checkout is never touched.</p>
        <h2>What is sent</h2><ul style="list-style:disc;padding-left:1.5em;max-width:44em">
        <li>The files of your active plugins and theme, including paid ones</li>
        <li>Your shop name, address, currency and software versions</li>
        <li>Up to 20 public products and 10 general discount rules</li></ul>
        <p style="max-width:44em"><strong>Never sent:</strong> orders, customers, passwords, payment settings or coupon codes. Check that no plugin folder holds a private key. You can disconnect at any time, which deletes every copy.</p>';
        whodunit_form('connect', 'Authorize and send the first copy',
            ($ready ? '' : '<p><label>Connection link<br><input class="regular-text code" name="link" required placeholder="https://…/#connect=wd_…"></label><br><span class="description">On the Whodunit board, choose Connect my WooCommerce store.</span></p>') .
            '<p><label><input type="checkbox" name="agree" value="yes" required> I manage this shop and may share these files.</label></p>');
        echo '</div>';
        return;
    }
    try { $s = json_decode(whodunit_call('/api/store/status', ['timeout' => 20]), true); }
    catch (RuntimeException $e) { $s = null; echo '<div class="notice notice-error"><p>' . esc_html($e->getMessage()) . '</p></div>'; }
    if ($s) {
        $case = $s['case'] ?? null;
        $busy = in_array($s['state'], ['queued', 'checking'], true);
        $title = $busy ? ('queued' === $s['state'] ? 'Waiting for the lab…' : ($case['stage'] ?? 'Checking…'))
            : ($s['problem'] ?: $s['health']);
        echo '<div class="card"><h2>' . esc_html($title) . '</h2>';
        if (!$busy && $case && !empty($case['detail'])) echo '<p>' . esc_html($case['detail']) . '</p>';
        if ($busy) echo '<p>This usually takes two to five minutes. You can leave this page.</p><meta http-equiv="refresh" content="15">';
        echo '<p><a class="button" target="_blank" rel="noopener noreferrer" href="' . esc_url(whodunit_link() . ($case ? '&case=' . $case['id'] : '')) . '">See the evidence ↗</a></p></div>';
        $fix = $busy ? null : ($s['fix'] ?? null);
        if ($fix && isset(get_option('whodunit_known', [])[$fix['slug']][$fix['to']])) {
            echo '<div class="card"><h2>Put back ' . esc_html($fix['slug'] . ' ' . $fix['to']) . '</h2>
            <p>Checkout passed twice in the lab with this version and your other plugins as they are. Your orders and settings are not changed.</p>
            <p><strong>Before you continue:</strong> some updates also change the database, and an older version may not understand those changes. Make a full backup first, and turn off automatic updates for this plugin.</p>';
            whodunit_form('restore', 'Replace ' . $fix['from'] . ' with ' . $fix['to'],
                '<input type="hidden" name="case" value="' . esc_attr($fix['case']) . '"><p><label><input type="checkbox" name="agree" value="yes" required> I have a full backup of this site.</label></p>');
            echo '</div>';
        }
        if (!$busy) {
            echo '<div class="card"><h2>Something wrong?</h2>';
            whodunit_form('check', 'Send a fresh copy and investigate',
                '<p><label>What did customers report?<br><input class="large-text" name="complaint" maxlength="240" placeholder="e.g. Customers can\'t pay"></label><br><span class="description">Leave it empty for a normal check. Leave out names and emails.</span></p>');
            echo '</div>';
        }
    }
    $error = get_option('whodunit_error');
    if ($error) echo '<p>Last automatic copy failed: ' . esc_html($error) . '</p>';
    echo '<p class="description">A new copy is sent after plugin changes, and once a day if anything else changed.</p>';
    whodunit_form('disconnect', 'Disconnect and delete every copy', '', 'link-delete');
    echo '</div>';
}

function whodunit_handle($do, $work) {
    add_action('admin_post_whodunit_' . $do, static function () use ($do, $work) {
        if ('POST' !== $_SERVER['REQUEST_METHOD'] || !whodunit_allowed()) wp_die('Access denied.', '', ['response' => 403]);
        check_admin_referer('whodunit-' . $do);
        try { $note = ['success', $work(wp_unslash($_POST))]; }
        catch (RuntimeException $e) { $note = ['error', $e->getMessage()]; }
        set_transient('whodunit_note_' . get_current_user_id(), $note, 300);
        wp_safe_redirect(admin_url('tools.php?page=whodunit'));
        exit;
    });
}

whodunit_handle('connect', static function ($post) {
    $link = trim((string) ($post['link'] ?? WHODUNIT_LINK));
    if ('yes' !== ($post['agree'] ?? '')) throw new RuntimeException('Confirm that you may share these files.');
    if (!whodunit_parse($link)) throw new RuntimeException('Copy the whole connection link from the Whodunit board.');
    update_option('whodunit_link', $link, false);
    try { whodunit_send('connected'); }
    catch (RuntimeException $e) { delete_option('whodunit_link'); throw $e; }
    if (!wp_next_scheduled('whodunit_daily')) wp_schedule_event(time() + DAY_IN_SECONDS, 'daily', 'whodunit_daily');
    return 'Connected. Whodunit is testing your first copy.';
});
whodunit_handle('check', static function ($post) {
    whodunit_send('manual', sanitize_text_field($post['complaint'] ?? ''));
    return 'A fresh copy was sent.';
});
whodunit_handle('restore', static function ($post) {
    if ('yes' !== ($post['agree'] ?? '')) throw new RuntimeException('Confirm that you have a full backup.');
    $s = json_decode(whodunit_call('/api/store/status', ['timeout' => 20]), true);
    $fix = $s['fix'] ?? null;
    if (!$fix || $fix['case'] !== ($post['case'] ?? '')) throw new RuntimeException('The result changed. Review it again.');
    $now = whodunit_scenario();
    if (($now['plugins'][$fix['slug']] ?? null) !== $fix['from'] || whodunit_fingerprint($now) !== get_option('whodunit_sent')) {
        throw new RuntimeException('The shop changed after this test. Send a fresh copy first.');
    }
    whodunit_restore($fix);
    try { whodunit_send('restored'); }
    catch (RuntimeException $e) { return $fix['slug'] . ' ' . $fix['to'] . ' is back. The new check did not start: ' . $e->getMessage(); }
    return $fix['slug'] . ' ' . $fix['to'] . ' is back. Whodunit is checking the shop again.';
});
whodunit_handle('disconnect', static function () {
    try { whodunit_call('/api/store/disconnect', ['method' => 'POST']); }
    catch (RuntimeException $e) { if (401 !== $e->getCode()) throw $e; }
    whodunit_forget();
    return 'Disconnected. Every copy was deleted.';
});

add_action('admin_notices', static function () {
    $screen = get_current_screen();
    if (!whodunit_link() || !whodunit_allowed() || !$screen || !in_array($screen->id, ['dashboard', 'plugins', 'update-core'], true)) return;
    $s = get_transient('whodunit_status');
    if (!is_array($s)) {
        try { $s = json_decode(whodunit_call('/api/store/status', ['timeout' => 8]), true) ?: []; }
        catch (RuntimeException $e) { $s = []; }
        set_transient('whodunit_status', $s, 10 * MINUTE_IN_SECONDS);
    }
    if (($s['health'] ?? '') === 'Checkout failed') {
        echo '<div class="notice notice-error"><p><strong>Customers may not be able to buy.</strong> ' . esc_html($s['case']['detail'] ?? '') .
            ' <a href="' . esc_url(admin_url('tools.php?page=whodunit')) . '">See what Whodunit found</a></p></div>';
    }
});
