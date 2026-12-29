#!/usr/bin/env bash
# Run as "sprite" on a fresh, private Ubuntu Sprites 2 lab with systemd.
set -euo pipefail
test "$(id -un)" = sprite
test "$(ps -p 1 -o comm=)" = systemd
cd "$HOME/whodunit"
sprite-env connectors list | python3 -c '
import json, sys
if json.load(sys.stdin)["connections"]:
    sys.exit("Remove all connectors from the lab before setup.")
print("Lab connections: 0")
'
sudo apt-get update -qq
sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  mariadb-server php-cli php-mysql php-curl php-gd php-xml php-mbstring \
  php-zip php-intl unzip ca-certificates
sudo systemctl enable --now mariadb
php -v
mariadb --version
test -d .venv || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python playwright==1.66.1
.venv/bin/python -m playwright install-deps chromium
.venv/bin/python -m playwright install --only-shell chromium
curl -fsSL --retry 2 https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar -o wp-cli.phar
sudo install -m 0755 wp-cli.phar /usr/local/bin/wp
wp --version
if [[ ! -f site/wp-load.php ]]; then
  wp core download --version=7.2 --path=site
fi
