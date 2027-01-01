# Setup and detailed behavior

The short version is in the [README](../README.md). Measurements are in the [engineering report](../ENGINEERING.md).

## What runs where

| Private Sprite | Work | Access |
| --- | --- | --- |
| whodunit-store | A disposable shop with a sample catalog and fictional orders | Box connector, general egress denied |
| whodunit-agent | FastAPI board, model decisions, case memory, scheduling and evidence | Box connector, optional OpenRouter, native exec and restore grants to the lab, backup trigger on the store |
| whodunit-lab | MariaDB, WordPress, WooCommerce and Playwright | No connectors, deny-all external egress |

The store sends a SQL dump, a ZIP of plugins and active theme, then a manifest with versions, active plugins, hashes and schema observations to Box. The agent takes the latest complete backup and uses the plugin files from the newest backup that passed checkout twice. It checks file sizes and hashes, rejects unsafe ZIP entries and sends a compressed bundle via the native execution grant. The lab independently checks content hashes before reusing any checkpoint plugin or theme directory. It loads the database and checks runtime versions, plugin versions and activation before visiting the loopback checkout. Every attempt starts with a fresh disk restore. Recordings, screenshots and PHP errors leave the lab before the next restore.

**Check now** requests a single snapshot from the store and checks that exact Box folder and manifest. A failed upload or a missing receipt stops the case. The button is disabled during another investigation and in offline review. Owner complaints and scheduled checks also require fresh snapshots. Unsupported complaints stop locally. The board groups consecutive matching patrol failures.

**Automatic selection** uses the timestamp in each completed backup folder. The agent saves the verifier observations for unmodified checkout attempts under `Whodunit/Checks` in Box. The most recent check for that folder must show two passes with the same cart, amounts, receipt and manifest SHA-256. Neither control orders nor successful reversions qualify. A failed recheck supersedes a previous pass. Backup labels and model output have no vote. The board identifies the reference and the check that qualified it.

Without a verified reference, the agent runs the latest unmodified backup twice. Two matching passes establish the first reference. Otherwise the result is inconclusive and the agent names no plugin. When the latest backup is already the newest verified one, only those two unmodified checks run. Legacy reports have no manifest digest, so they need a fresh check before they count. Keep the dedicated Box workspace private. Hashes detect content changes but cannot authenticate a malicious editor of both the report and the backup.

**The control** uses the latest database, including current products, promotions and orders. The lab first replaces updated plugins with their earlier versions and removes additions, including their activation entries. A change in WordPress, PHP, theme, removed plugins or existing plugin activation blocks the comparison. WooCommerce looks for a published, purchasable item in stock and a published coupon that applies to one unit in a guest cart. It checks usage, expiration and cart restrictions. With no applicable discount it runs checkout only. With no usable product it stops and reports that no checkout was attempted.

The first browser checkout records the item, optional coupon, total before discounts, final checkout total, receipt total and any receipt discount. Every later attempt reuses that exact selection and compares each observed amount with the first control. An update cannot make a coupon disappear and silently switch to a checkout-only test. The browser must receive an order confirmation and a matching receipt. The board shows the measured control amounts and any observed differences.

**The board** opens on a home page with the current checkout status, one complaint box and three shortcuts: **Check now**, **Last night** and **Latest case**. A case page shows the verdict and the suspects, with the recordings, proof, fix, test order and notes one tab away. The notes hold the exact finding and links to the original Box evidence. Only the verifier can mark a checkout as passing. A whole-site complaint such as "My website broke" runs the checkout test, and the case notes say that nothing else was checked.

**The model** has two jobs. It reads the complaint and pulls out the coupon or product the owner named. A quoted detail counts only if it appears in the owner's own words. It also ranks the changed plugins. For that it sees opaque IDs, the failed checkout step, PHP error counts and the names of WooCommerce hooks near the changed lines. Plugin names, source code, SQL and log text never enter a prompt. A past conviction or a PHP fatal error outranks the model. The ranking changes the order of experiments, never the verdict. A single [OpenRouter connector](https://docs.fly.io/sprites/sprites-2/connectors) is detected automatically and tried first with [free routing](https://openrouter.ai/docs/guides/routing/routers/free-router). A local Qwen3 0.6B model is the fallback, then fixed rules. The board records which model answered.

**Named coupons and products** are looked up in the store data before the first browser run. If the coupon is missing, expired, used up or turned off, or the product is unpublished, out of stock or has no price, the case ends with that reason and no plugin is tested. If WooCommerce refuses the coupon for one item in a guest cart, the case reports WooCommerce's own message as inconclusive. If a requested product has no exact match or multiple published products share its name, the investigation stops before checkout. A missing coupon also stops the investigation. The agent checks the recorded cart against the request before using a case for a reference or a repair.

**The experiment budget** defaults to 12 individual browser attempts. Set `WHODUNIT_ATTEMPTS` on the agent to an even number from 2 to 36. Higher limits can cost more and take longer. A healthy patrol uses two attempts for a direct check or four when comparing two backups. It opens no case. Two control checkouts must agree. If the control fails, the agent still tries the shop as it is now. Two more failures leave the cause inconclusive. A failed control cannot clear any plugin, even if both configurations fail at the same step. To investigate a regression, the latest plugins must fail twice at the same step. Otherwise the agent reports that it could not reproduce the regression or that results are inconclusive. A previous conviction in Box moves that plugin to the front. With up to four changes the agent undoes the prime suspect first, twice. With four changes, if that works, it then keeps only that change. Two more failures clear everyone else, so a well-ranked case needs eight attempts instead of twelve. Two successful alternatives require a passing joint reversion for a confirmed interaction. The two-change control already provides that check. At four changes, individual trials can exhaust the budget and leave the interaction unconfirmed. Larger sets are halved, unless the PHP log shows a fatal error in exactly one changed plugin. That one is tested first. When paired splits will not fit, a single group result can direct the next test. Each individual remedy still needs two matching passes. Extra budget can fund a complementary search and joint test. A working single mitigation cannot exclude untested interactions. Contradictory, unstable and unresolved searches end without a diagnosis. The model cannot authorize repairs.

## Connect a shop and a planner

Each installation needs its own private Box workspace and one compatible store with the fixed backup service and lab runtime. On the agent, put that store's exact HTTPS homepage in ~/whodunit/store-url.txt or set WHODUNIT_STORE_URL. This mapping is operator-managed. Verify it against the backup service before enabling it. Entering the paired URL in **Check a website** triggers a fresh lab case. Other supported HTTPS URLs return the HTTP status, page title and timing of one GET. No cookies, forms, redirect following, credential-bearing links or checkout attempt. Private addresses are refused. Use only sites you are authorized to test. The URL does not grant administrative access.

To add a planner, use [Fly Custom API](https://docs.fly.io/sprites/api/2026-12-01/connectors/create-a-custom-api-connector) named whodunit-openrouter. Use https://openrouter.ai as the base, Bearer authentication, and the [key information endpoint](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key) as the test URL. Limit access to the agent with prefix and label policy. Enter credentials only in the connector. Do not include customer information in complaints. A provider can return an empty or invalid response. Local inference and deterministic routing are fallbacks.

## Run locally for development

Use Python 3.12. Use an isolated environment with the development dependencies for API and browser tests. Node.js runs the board tests. Synthetic tests cover every single update and pair among three and four candidates. They do not constitute a live conflict.

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -b
node --test tests/board.test.js
ruff check .
ruff format --check .
python -m ops.assess_replay docs/evidence/replay.json
# Optional Chromium decision flow with a local test operator
python -m playwright install chromium
PYTHONPATH=. python tests/browser_owner.py
WHODUNIT_REVIEW=/absolute/path/to/cases python -m uvicorn server:app --host 127.0.0.1
```

Run commands from the repository root. A review directory contains a subdirectory per case with report.json and numbered folders for each attempt. An empty directory shows the empty state. Review mode is read-only. Use a private Sprite for real investigations.

## Provision the demo once

You need [flyctl](https://docs.fly.io/flyctl/install) 0.5.34 or later, an organization on [Sprites 2](https://docs.fly.io/sprites/sprites-2/overview), and Bash. The Free plan allows three Sprites in total, including sleeping ones, so check the inventory first. Going over the [free allowance](https://docs.fly.io/about/free-plan) can start charges. Keep the lab and store URLs private. The board can be public: connected shops' cases stay private, but any visitor can start runs, so set a spend limit on each Sprite.

1. Create the agent and build the lab.

```bash
ORG=your-org-slug
AGENT=whodunit-agent
LAB=whodunit-lab
STORE=whodunit-store
lab_exec() { flyctl sprites exec -o "$ORG" -s "$LAB" --no-port-forward -- "$@"; }
agent_exec() { flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- "$@"; }

flyctl sprites list -o "$ORG" --json
flyctl sprites create -o "$ORG" "$AGENT" --no-start --skip-console --json
flyctl sprites create -o "$ORG" "$LAB" --no-start --skip-console --label whodunit-lab
flyctl sprites spend-limit set -o "$ORG" "$AGENT" 0.25
flyctl sprites spend-limit set -o "$ORG" "$LAB" 0.40

tar -C lab/provision -cf - . | flyctl sprites exec -o "$ORG" -s "$LAB" --stdin --no-port-forward -- sh -c 'mkdir -p ~/whodunit && tar -C ~/whodunit -xf -'
lab_exec bash /home/sprite/whodunit/install.sh
lab_exec bash /home/sprite/whodunit/site.sh
lab_exec /home/sprite/whodunit/.venv/bin/python /home/sprite/whodunit/checkout.py
```

The spend limits are monthly estimates for each Sprite. They don't cap the organization.

Save a clean checkpoint. `engine.py` expects it to be `v1`, so change it there if yours has another ID.

```bash
lab_exec sudo systemctl stop whodunit-web mariadb
lab_exec sync
flyctl sprites checkpoint create -o "$ORG" -s "$LAB" --comment golden --json
flyctl sprites checkpoint list -o "$ORG" -s "$LAB" --json
```

Let the agent run and restore the lab through native [grants](https://docs.fly.io/sprites/sprites-2/internal-network), then cut the lab off from the internet with an [egress policy](https://docs.fly.io/sprites/sprites-2/egress-policies). The last two commands prove that checkout works and that outside requests are denied. Look for `example.com` with the reason `policy_denied`. The audit can lag by about a minute.

```bash
flyctl sprites grants create -o "$ORG" whodunit-exec --source "$AGENT" --target "$LAB/sprite.exec"
flyctl sprites grants create -o "$ORG" whodunit-restore --source "$AGENT" --target "$LAB/sprite.restore"
lab_exec sudo systemctl stop whodunit-web mariadb
flyctl sprites network-policy set -o "$ORG" "$LAB" --file lab/provision/deny-all.json --yes
agent_exec sprite-env sprite exec "$LAB" --no-stream -- sudo systemctl stop whodunit-web mariadb
agent_exec sprite-env sprite restore "$LAB" v1
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward --stdin -- python3 - < lab/provision/verify_lab.py
flyctl sprites api -o "$ORG" "/v1/sprites/$LAB/policy/network/audit" -H 'Sprites-Api-Version: 2026-12-01'
```

2. Fork the store from the clean lab and connect Box.

```bash
flyctl sprites fork -o "$ORG" "$LAB" --checkpoint v1 --name "$STORE" --json
flyctl sprites labels add -o "$ORG" whodunit-box "$AGENT" "$STORE"
flyctl sprites network-policy show -o "$ORG" "$STORE" --json
```

The store must also deny all egress. If it did not inherit the policy, apply `lab/provision/deny-all.json` to it. In the [Fly dashboard](https://fly.io/dashboard) open **Sprites → Connectors → Add connector → Box**. Use a dedicated Box account, because the connector can read and write the whole account. Turn off **Allow all sprites**, set the name prefix to `whodunit-` and require the `whodunit-box` label. Confirm that only the store and the agent are listed. Restrict any OpenRouter connection to the agent. Keys stay in the connector and never go on a Sprite.

3. Install the official WordPress packages and capture the first snapshot. Only run this initial setup on a new demo store.

```bash
python ops/deploy.py store --org "$ORG" --with-fixtures
flyctl sprites exec -o "$ORG" -s "$STORE" --no-port-forward -- bash -lc '
  set -eu
  cd ~/whodunit/site
  wp config set WP_HTTP_BLOCK_EXTERNAL true --raw
  wp eval-file ../app/store/seed.php
  wp plugin install "$HOME"/whodunit/app/fixtures/good/*.zip --activate --force
  cd ../app
  python3 -m store.backup
'
```

Each backup stays under 49 MB per file. The store uploads the manifest last. For an existing store, deploy with `python ops/deploy.py store --org "$ORG"` without rerunning fixture setup.

4. Register the [internal TCP service](https://docs.fly.io/sprites/sprites-2/internal-network) and [grant](https://docs.fly.io/flyctl/cmd/fly_sprites_grants) only the agent access to it. The fixed request takes a snapshot using the existing Box connector. It reads WordPress settings with SQL SELECT queries and reads core, plugin and theme versions directly from file headers. It does not start WordPress or load any plugin to collect metadata. The lab independently checks those versions after restore. It cannot request a plugin change, a shell command or a database restore. The lab has no grant to the store.

```bash
flyctl sprites services register -o "$ORG" "$STORE" backup --protocol tcp --port 8091 --cwd /home/sprite/whodunit/app -- python3 -m store.service
flyctl sprites grants create -o "$ORG" whodunit-backup --source "$AGENT" --target "$STORE/backup"
flyctl sprites services status -o "$ORG" "$STORE" backup --json
```

After updating the code on an existing store, use `flyctl sprites services restart -o "$ORG" "$STORE" backup` to load the new files. Waking a suspended Sprite during an upload can start the previous code. Verify the service is internal and the sole source is the agent. Remove this permission with `flyctl sprites grants delete -o "$ORG" whodunit-backup --service backup` if you retire the button.

5. Deploy the agent. The optional [local model](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) uses a pinned 639 MB download with SHA-256 verification. Omit the local-model step to use only the connector or the scripted fallback.

```bash
python ops/deploy.py agent --org "$ORG"
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- bash -lc '
  cd ~/whodunit
  uv venv --python 3.12 .venv
  uv pip install --python .venv/bin/python -r app/requirements.txt
'
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward --stdin -- bash -s < ops/local-model.sh
ROOT=/home/sprite/whodunit
flyctl sprites services register -o "$ORG" "$AGENT" http --port 8080 --cwd "$ROOT/app" -- "$ROOT/.venv/bin/python" -m uvicorn server:app --host 0.0.0.0 --port 8080
flyctl sprites info -o "$ORG" "$AGENT"
```

Open the authenticated URL as an admin. Use **Check now** before any updates. Wait for two passes before changing plugins on the demo store. For a later test, change the demo plugins and use the button again. Use **New case** for a complaint to take a fresh backup and investigate it. The command-line equivalents are below.

```bash
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- "$ROOT/.venv/bin/python" "$ROOT/app/casebook.py" --backup
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- "$ROOT/.venv/bin/python" "$ROOT/app/casebook.py" --complaint "Coupons stopped working"
```

To exercise the bundled update batch and measure schema changes on a disposable fixture, the store operator can run `python3 -m store.backup current --upgrade fixtures/broken/*.zip` from the store app directory after the first verified check. This is a manual setup step that changes the demo plugins. The board never calls it.

6. Set up [nightly patrol](https://docs.fly.io/sprites/sprites-2/automations). Run once while paused. Wait for the latest finished timestamp and a zero exit code before resuming.

```bash
flyctl sprites automations create -o "$ORG" "$AGENT" nightly --paused --after sleep_if_woken --cron '15 2 * * *' --timezone Asia/Kolkata --exec --timeout 25m -- "$ROOT/.venv/bin/python" "$ROOT/app/casebook.py" --nightly
flyctl sprites automations run -o "$ORG" "$AGENT" nightly
flyctl sprites automations get -o "$ORG" "$AGENT" nightly --json
flyctl sprites automations resume -o "$ORG" "$AGENT" nightly
```

Each patrol captures a new snapshot and checks its receipt. Use `flyctl sprites automations pause -o "$ORG" "$AGENT" nightly` to conserve the remaining trial. A lock prevents concurrent restores. Retry an interrupted Box upload with `casebook.py --refile CASE_ID` on the agent for a report marked Archive pending.

To clear the board, for example before recording a demo, run `casebook.py --shelve` the same way. It moves the demo shop's cases to `shelved/` on the agent and sets past convictions aside in Box. Nothing is deleted, and verified backups still serve as references. To undo it, move the case folders back into `cases/`.

A connected shop can also use a child theme, sell only variations, or use the classic `[woocommerce_checkout]` page. The plugin reports which checkout the shop uses and the lab tests the same kind.

## Limits and verification

This is a private, single-store hackathon demo. It tests one item and at most one coupon. It supports simple products and fully specified variations, the English WooCommerce block checkout, plain permalinks, a fictional US guest and cash on delivery. A shipping zone must cover the test address for physical products. A coupon must be usable by the guest and reduce the cart price. Email-restricted codes are skipped. A failure to establish a repeatable control prevents attribution. Mail is blocked. No real customers, banking credentials, arbitrary sites or multisite are supported. Added plugins and changed versions are candidates. A file change at an unchanged version is detected and investigated, but never repaired automatically. The demo inventory expects the standard wp_options table, one versioned plugin per folder and a versioned theme. Missing or changed schema signals are warnings. Deferred or data-only migrations may be missed, so never treat a successful lab reversion as approval for a production downgrade. The SQL dump and PHP execute inside the disposable lab. Checksums catch transfer errors but do not authenticate a malicious backup. Keep the Box account and both trusted Sprites private.

The setup scripts in `store/` and `lab/provision/` create sample products. Investigations never read those fixtures.
