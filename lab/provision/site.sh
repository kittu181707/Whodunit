#!/usr/bin/env bash
# Lab only. No payment, email, external DB, or public listener.
set -euo pipefail
cd "$HOME/whodunit/site"
test "$(id -un)" = sprite
sudo systemctl start mariadb
sudo mariadb <<'SQL'
CREATE DATABASE IF NOT EXISTS whodunit CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'sprite'@'localhost' IDENTIFIED VIA unix_socket;
GRANT ALL ON whodunit.* TO 'sprite'@'localhost';
SQL
if [[ ! -f wp-config.php ]]; then
  wp config create --dbname=whodunit --dbuser=sprite --dbhost=localhost --skip-salts --extra-php <<'PHP'
define('WP_ENVIRONMENT_TYPE', 'local');
define('DISABLE_WP_CRON', true);
define('AUTOMATIC_UPDATER_DISABLED', true);
define('WP_AUTO_UPDATE_CORE', false);
define('DISALLOW_FILE_EDIT', true);
define('WP_DEBUG_DISPLAY', false);
PHP
  wp config shuffle-salts
  chmod 600 wp-config.php
fi
mkdir -p wp-content/mu-plugins
cat >wp-content/mu-plugins/no-mail.php <<'PHP'
<?php
// Keep the lab from sending WordPress email, including installation messages.
add_filter('pre_wp_mail', '__return_true');
PHP
if ! wp core is-installed; then
  openssl rand -hex 32 | wp core install --url=http://127.0.0.1:8080 \
    --title='Whodunit Lab' --admin_user=lab_admin --prompt=admin_password \
    --admin_email=lab@example.invalid --skip-email
fi
if ! wp theme is-active twentytwentyfive; then
  wp theme install twentytwentyfive --version=1.5 --activate
fi
if ! wp plugin is-active woocommerce; then
  wp plugin install woocommerce --version=11.4.1 --activate
fi
wp core version
wp plugin list --fields=name,status,version --skip-update-check
wp theme get twentytwentyfive --field=version
wp eval-file ../fixture.php
sudo install -m 0644 ../whodunit-web.service /etc/systemd/system/whodunit-web.service
sudo systemctl daemon-reload
sudo systemctl enable --now whodunit-web.service
systemctl is-active mariadb whodunit-web
