# Set up Whodunit

[Overview](../README.md) · [How to connect a store](../README.md#connect-a-store) · [Operator guide](operator.md) · [Test results](engineering.md)

## What runs where

| Component | Responsibility | Access |
| --- | --- | --- |
| Agent Sprite | Serves the board, tracks cases, selects experiments and archives results | Box, optional OpenRouter, lab execution and restore grants, private store backup trigger |
| Lab Sprite | Runs WordPress, MariaDB, WooCommerce and Chromium | No connectors. External network traffic is blocked after setup. |
| Private store Sprite | Hosts an optional controlled shop with fictional orders | Box connector and a private backup endpoint. General outbound traffic is blocked. |
| Connected WordPress site | Exports a limited copy and handles an approved plugin replacement | Its paired Whodunit endpoint over HTTPS |

The three-Sprite setup below includes the private test store. A shop connected through the WordPress plugin stays on its own host. The two paths supply different data to the lab.

### Connected WordPress sites

The [WordPress plugin](../wordpress/whodunit/whodunit.php) sends the agent the active plugin and theme files, version information, store address, currency, up to 20 products and up to 10 general discount rules. The agent validates the export and writes it to the store’s workspace in Box. Customers, orders, passwords, original coupon codes and database settings stay on the site. The lab creates its own coupon codes.

Automatic checks depend on WP-Cron. See [connected shops](operator.md#connected-shops) for the pairing secret, copy limits and restoration flow. A public URL alone cannot authorize an export. The separate page check reads one public HTTPS response and reports status, title and timing. It does not follow redirects, submit forms or test a purchase.

### Private test store

The store uploads a SQL dump and software archive to Box, then writes a manifest with file hashes and versions. **Check now**, a complaint or a scheduled check requests a fresh snapshot from the internal backup service. The agent verifies its receipt before starting. Set `WHODUNIT_STORE_URL` on the agent or put the exact HTTPS homepage in `~/whodunit/store-url.txt` to associate a URL with this private service. Check the mapping before enabling it. A matching URL can start a fresh investigation.

### What counts as a result

- **Reference.** The agent takes the newest complete Box copy whose latest check shows two matching purchases with unchanged plugins and the same manifest hash. A later failure disqualifies a copy. A successful experiment cannot qualify it. Without a reference, the agent can check the current copy but cannot attribute an earlier regression.
- **Comparison.** Each attempt starts from the lab checkpoint and uses the latest available data. The control undoes plugin updates and additions in the lab. If the plugin set is unchanged, the agent tests the latest copy directly. WordPress, PHP, theme and removed-plugin changes block comparisons on the private test store. On connected sites they are recorded as context while the lab uses its own runtime and the current theme.
- **Purchase.** WooCommerce selects a purchasable product and, where available, an applicable coupon. The browser records the cart, totals and receipt. Later attempts repeat the same selection. A missing product stops the test. A missing or ineligible requested coupon cannot silently turn into a checkout-only success.
- **Search.** The default budget is 12 browser attempts. Set `WHODUNIT_ATTEMPTS` to an even number from 2 to 36. Smaller sets are tested individually. For larger sets the agent can test groups before narrowing the search. A single trial can guide the next experiment. Attribution requires repeatable failures and a repeatable remedy. [Benchmark results](engineering.md#how-much-can-the-search-resolve) show where the search stops.
- **Persistence.** Before the next reset, the agent retrieves browser recordings, screenshots and diagnostic output. It stores case evidence outside the lab. A missing upload receipt or a hash mismatch stops the operation. Keep the Box workspace private because hashes alone cannot detect someone replacing both an archive and its manifest.

### Optional OpenRouter connector

Grant only the agent access to one [OpenRouter connector](https://docs.fly.io/sprites/sprites-2/connectors). For a [Custom API connector](https://docs.fly.io/sprites/api/2026-12-01/connectors/create-a-custom-api-connector), use the name `whodunit-openrouter`, base URL `https://openrouter.ai`, Bearer authentication and the [key information endpoint](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key) as the test URL. Enter the key only in the connector.

The agent uses [free routing](https://openrouter.ai/docs/guides/routing/routers/free-router) to interpret complaints and rank candidates. The ranking prompt contains plugin identifiers, the failed step, PHP error counts and relevant WooCommerce hook names. Keep personal data and secrets out of complaints. The board records the model used. If no model responds, the agent can use a local Qwen model or fall back to rules. The browser verifies purchases in all three modes.

## Run locally for development

Run the following from the repository root in an activated Python 3.12 environment on Linux or WSL. Use Node.js for the board tests.

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -b
node --test tests/board.test.js
ruff check .
ruff format --check .
python -m ops.assess_replay docs/evidence/replay.json
```

The [owner console test](../tests/browser_owner.py) uses a local test operator and Chromium.

```sh
python -m playwright install chromium --only-shell
PYTHONPATH=. python tests/browser_owner.py
```

To view archived cases without starting an investigation, set `WHODUNIT_REVIEW` to a directory with one subdirectory per case. Each case has a `report.json` and numbered attempt folders. An empty directory shows the start page.

```sh
WHODUNIT_REVIEW=/absolute/path/to/cases python -m uvicorn agent.server:app --host 127.0.0.1
```

## Provision the demo once

Use Bash, [flyctl](https://docs.fly.io/flyctl/install) 0.5.34 or later and an organization with [Sprites 2](https://docs.fly.io/sprites/sprites-2/overview). Check the [plan allowance](https://docs.fly.io/about/free-plan) and existing Sprites first. This setup creates three Sprites and can incur charges. Keep the store and lab private. A public board lets visitors start investigations, so configure spend limits before opening access.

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

The example spend limits apply to individual Sprites. Check your organization’s total separately.

Save a clean checkpoint. [`agent/engine.py`](../agent/engine.py) expects it to be `v1`, so change it there if yours has another ID.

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

Block general outbound traffic on the store too. If it did not inherit the policy, apply `lab/provision/deny-all.json` to it. In the [Fly dashboard](https://fly.io/dashboard) open **Sprites → Connectors → Add connector → Box**. Use a dedicated Box account, because the connector can read and write the whole account. Turn off **Allow all sprites**, set the name prefix to `whodunit-` and require the `whodunit-box` label. Confirm that only the store and the agent are listed. Restrict any OpenRouter connection to the agent. Keys stay in the connector and never go on a Sprite.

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

5. Deploy the agent. The [deployment script](../ops/deploy.py) packages the Python modules under `agent/` and supplies the existing Sprite commands `server:app`, `casebook.py` and `receipts.py`. Use `agent.server:app` when running directly from the repository. The optional [local model](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) uses a pinned 639 MB download with SHA-256 verification. Omit the local-model step to use only the connector or the scripted fallback.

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

Open the authenticated URL as an admin. Use **Check now** before any updates. Wait for two passes before changing plugins on the demo store. For a later test, change the demo plugins and use the button again. Enter a complaint and select **Investigate** to test a fresh copy. The command-line equivalents are below.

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

Each scheduled check captures a new snapshot and checks its receipt. Use `flyctl sprites automations pause -o "$ORG" "$AGENT" nightly` to conserve the remaining trial. A lock prevents concurrent restores. Retry an interrupted Box upload with `casebook.py --refile CASE_ID` on the agent for a report marked Archive pending.

To clear the board, for example before recording a demo, run `casebook.py --shelve` the same way. It moves the demo shop's cases to `shelved/` on the agent and sets past convictions aside in Box. Nothing is deleted, and verified backups still serve as references. To undo it, move the case folders back into `cases/`.

## Limits and verification

The connected store export has a 49 MB upload limit. The compressed bundle sent to the lab must fit within 36 MB after omitting unchanged files already in the checkpoint. The lab compares file hashes before reuse. The private store expects standard WordPress tables, a versioned theme and one versioned plugin per directory. It needs a shipping zone covering the fictional US guest when physical items are tested.

Check [supported purchases and repair constraints](engineering.md#limits) before approving changes. A database migration can make a downgrade unsafe even when the browser test passes. Maintain an independent full backup before replacing files.
