# Whodunit

A small shop can lose orders all night after a plugin update. Rolling back the whole shop can erase new orders. Whodunit replays checkout in an isolated WooCommerce copy, tests reversible plugin changes and gives the owner a report with recordings. No experiment writes to the store.

For small shop owners and their maintainers. Whodunit aims to reproduce the reported failure, test a narrow remedy, and preserve the orders received since the previous backup. See the [engineering report](ENGINEERING.md) for measurements, independent checks and unsupported cases.

```mermaid
flowchart LR
  Owner -->|complaint or paired shop URL| Agent
  Agent -->|fixed backup request| Store
  Store -->|manifest last| Box
  Box -->|checked reference and latest| Agent
  Agent -->|restore v1 before each trial| Lab
  Lab -->|verifier observations and recordings| Agent
  Agent -->|evidence and history| Box
  Agent -->|limited planning choices| OpenRouter
  Owner -->|exact approval via trusted Windows app| Store
```


## Validation at a glance

Reviewed from [dc3dcbc](https://github.com/kittu181707/Whodunit/commit/dc3dcbc). [fd98fce](https://github.com/kittu181707/Whodunit/commit/fd98fce) changed the selector and snapshot comparison. [79d1a3b](https://github.com/kittu181707/Whodunit/commit/79d1a3b) added the owner, recovery, onboarding and memory work. [5a1e409](https://github.com/kittu181707/Whodunit/commit/5a1e409) covered older links and the blind content test. [Detailed results and limits](ENGINEERING.md#final-validation) distinguish live tests, simulated decisions and generated cases.

| Requirement | Status | Evidence and boundary |
| --- | --- | --- |
| 1. Owner decisions | Partially implemented | [Windows app](ops/launch.py) read a real journal. [Browser approval](tests/browser_owner.py) used a test operator. A preauthorized, dedicated workstation remains necessary. |
| 2. Interruption supervision | Partially implemented | [Lab recovery](tests/live_recovery.py) survived four kill points. [Restart reconciliation](ops/desktop.py) used controlled tests. Unknown state pauses. |
| 3. Independent incident | Verified | [Live selector and eight fresh trials](docs/validation/published.json) reproduced one published FAZ and Mailchimp conflict. Removing either addition worked in the lab. |
| 4. Bounded search | Verified | [Benchmark](ops/compare_search.py) improved from 34 to 42 exact matches among 106 synthetic single faults at 12 attempts. A 36-attempt ceiling gave 106 matches. |
| 5. Same-version changes | Verified | [File comparison](snapshots.py) and [blind generated trial](docs/validation/content.json) found a changed build at an unchanged version. No automated repair. |
| 6. Data preservation | Partially implemented | [Maintenance checks](store/maintenance.py) blocked a competing lab writer. All three lab orders and SQL matched across interruptions. A busy shop or migration requires review. |
| 7. Background alerts | Verified | [Windows display receipt](docs/validation/notification.json) with dashboard closed. Opt in and leave the owner process running. |
| 8. Merchant onboarding | Partially implemented | [WordPress admin](tests/live_wp_admin.py), local preview, [reviewed package matching](onboarding.py) and isolated catalog checkout passed. A maintainer still supplies archives. |
| 9. Personal memory | Verified | [Companion](companion.py) retrieved both prior demo repairs and tied an order follow-up to the latest receipt. |
| 10. Regression and live verification | Partially implemented | 140 Python and 22 Node tests passed, plus Chromium, private Fly, Box, OpenRouter and WordPress checks. No fresh live owner exchange through the new app. |
| 11. Engineering record | Verified | [Methods, evidence, remaining risks and reproduction](ENGINEERING.md#final-validation). |

The [Hack-mas brief](https://fly.io/hackmas/) calls for a personal agent on a Sprite with a connector. The private agent runs on Fly and used Box for persistent evidence and OpenRouter for bounded planning. Public sharing, demo production and submission remain separate. Production maintenance and access to arbitrary shops through a URL are **unsupported**.

## Private demo results

A deliberate guest-coupon regression on the [WooCommerce storefront](docs/storefront.png) failed twice with the updated plugin. Reverting that plugin alone worked twice in the lab. After approval the operator exchanged the plugin directory on the demo shop. A fresh snapshot passed all four lab checkouts and its full database digest matched. See [the operator guide](ENGINEERING.md#repair-boundary) before preparing a demo repair.

![Whodunit case with six experiments, replay and verified repair](docs/repair.png)

A separate [published checkout conflict](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/) reproduced in the isolated Fly lab. Two independently published plugins blocked guest checkout together. Both control runs and both attempts with each plugin alone passed. The [live agent run](docs/validation/published.json) chose its own experiments. For the earlier fixed experiment matrix, see the [eight observations](docs/extension-replay/report.json), [checkout screenshot](docs/extension-replay/checkout.png) and [assessment method](ENGINEERING.md#published-plugin-conflict).

The [live test records](docs/live-checks/README.md) include a blind six-plugin search, two independent faults, recovery after process termination, scheduled detection, browser delivery, an approved repair and a WordPress admin export tested through Box and Fly. For isolated repeat tests, the [operator guide](docs/operator.md) explains the access and restoration boundaries.

## Use Whodunit

- **Paired shop** — Check a fresh backup, file a complaint or ask a follow-up. On the private board, a case remembers up to 24 question and answer pairs. Optional browser alerts need the board open. Windows alerts work with it closed while the owner app runs.
- **Repair review** — Double-click **Whodunit Owner** on the [provisioned Windows workstation](docs/operator.md#windows-owner-app). Select a proposal, confirm maintenance conditions and approve the exact plan. The fallback is `python -m ops.console --org "$ORG"`. Review the evidence, exact versions and plan fingerprint before any decision. The model has no maintenance access.
- **Another site** — A public URL provides a page check. The [WordPress exporter](wordpress/whodunit/whodunit.php) supports a limited, manual catalog replay using reviewed software packages. The exporter cannot access or repair another site from its URL.

See the [operator guide](docs/operator.md) for access requirements, recovery, onboarding, limits and reproducible live checks.

![Private checkout status and case discussion](docs/companion.png)

## What runs where

| Private Sprite | Work | Access |
| --- | --- | --- |
| whodunit-store | A disposable shop with a sample catalog and fictional orders | Box connector, general egress denied |
| whodunit-agent | FastAPI board, model decisions, case memory, scheduling and evidence | Box connector, optional OpenRouter, native exec and restore grants to the lab, backup trigger on the store |
| whodunit-lab | MariaDB, WordPress, WooCommerce and Playwright | No connectors, deny-all external egress |

The store sends a SQL dump, a ZIP of plugins and active theme, then a manifest with versions, active plugins, hashes and schema observations to Box. The agent takes the latest complete backup and uses the plugin files from the newest backup that passed checkout twice. It checks file sizes and hashes, rejects unsafe ZIP entries and sends a compressed bundle via the native execution grant. The lab independently checks content hashes before reusing any checkpoint plugin or theme directory. It loads the database and checks runtime versions, plugin versions and activation before visiting the loopback checkout. Every attempt starts with a fresh disk restore. Recordings, screenshots and PHP errors leave the lab before the next restore.

**Back up and check now** requests a single snapshot from the store and checks that exact Box folder and manifest. A failed upload or a missing receipt stops the case. The button is disabled during another investigation and in offline review. Owner complaints and scheduled checks also require fresh snapshots. Unsupported complaints stop locally. The board groups consecutive matching patrol failures.

**Automatic selection** uses the timestamp in each completed backup folder. The agent saves the verifier observations for unmodified checkout attempts under `Whodunit/Checks` in Box. The most recent check for that folder must show two passes with the same cart, amounts, receipt and manifest SHA-256. Neither control orders nor successful reversions qualify. A failed recheck supersedes a previous pass. Backup labels and model output have no vote. The board identifies the reference and the check that qualified it.

Without a verified reference, the agent runs the latest unmodified backup twice. Two matching passes establish the first reference. Otherwise the result is inconclusive and the agent names no plugin. When the latest backup is already the newest verified one, only those two unmodified checks run. Legacy reports have no manifest digest, so they need a fresh check before they count. Keep the dedicated Box workspace private. Hashes detect content changes but cannot authenticate a malicious editor of both the report and the backup.

**The control** uses the latest database, including current products, promotions and orders. The lab first replaces updated plugins with their earlier versions and removes additions, including their activation entries. A change in WordPress, PHP, theme, removed plugins or existing plugin activation blocks the comparison. WooCommerce looks for a published, purchasable item in stock and a published coupon that applies to one unit in a guest cart. It checks usage, expiration and cart restrictions. With no applicable discount it runs checkout only. With no usable product it stops and reports that no checkout was attempted.

The first browser checkout records the item, optional coupon, total before discounts, final checkout total, receipt total and any receipt discount. Every later attempt reuses that exact selection and compares each observed amount with the first control. An update cannot make a coupon disappear and silently switch to a checkout-only test. The browser must receive an order confirmation and a matching receipt. The board shows the measured control amounts and any observed differences.

**The board** accepts a complaint and shows the control, the suspects, the latest checkout, previous reversions, available videos, exact version changes and links to the original Box evidence. An owner can open the last patrol independently of the case history. Only the verifier can mark a checkout as passing.

**The planner** classifies the complaint and picks the next single reversion from permitted IDs. The agent counts passes and failures directly from the verifier rows. A keyword check catches obvious payment and discount misclassifications. The deterministic verdict is displayed separately. A local Qwen3 0.6B model was used for the live demo. A single [OpenRouter connector](https://docs.fly.io/sprites/sprites-2/connectors) is detected automatically and tried first with [free routing](https://openrouter.ai/docs/guides/routing/routers/free-router). The free route was verified on the agent through Fly Custom API. The board records each accepted response’s actual model when provided. A connector sends the complaint and compact observations to the model provider. Plugin source, SQL and logs never enter the model prompt. Without an available model the app labels the scripted fallback.

**The experiment budget** defaults to 12 individual browser attempts. Set `WHODUNIT_ATTEMPTS` on the agent to an even number from 2 to 36. Higher limits can cost more and take longer. A healthy patrol uses two attempts for a direct check or four when comparing two backups. It opens no case. Two control checkouts must agree. To investigate a regression, the latest plugins must then fail twice at the same step. Otherwise the agent reports that it could not reproduce the regression or that results are inconclusive. A previous conviction in Box moves that plugin to the front. With up to four changes the agent tries individual reversions twice. Two successful alternatives require a passing joint reversion for a confirmed interaction. The two-change control already provides that check. At four changes, individual trials can exhaust the budget and leave the interaction unconfirmed. Larger sets are halved. When paired splits will not fit, a single group result can direct the next test. Each individual remedy still needs two matching passes. Extra budget can fund a complementary search and joint test. A working single mitigation cannot exclude untested interactions. Contradictory, unstable and unresolved searches end without a diagnosis. The model cannot authorize repairs.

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
python -m ops.assess_replay docs/extension-replay/report.json
# Optional Chromium decision flow with a local test operator
python -m playwright install chromium
PYTHONPATH=. python tests/browser_owner.py
WHODUNIT_REVIEW=/absolute/path/to/cases python -m uvicorn server:app --host 127.0.0.1
```

For an optional real browser regression, run `PYTHONPATH=. ../.venv/bin/python tests/live_checkout.py` from a full checkout on the agent Sprite with the existing lab grants and Box connector. The lean agent deployment omits tests. This check takes the investigation lock and restores the disposable lab, reads the backup pair and tests a different item against expired, exhausted, inapplicable and valid discounts. It then changes the lab price, disables coupons and empties the available stock. The lab returns to checkpoint v1 at the end. This uses Sprite compute credits.

Run commands from the repository root. A review directory contains a subdirectory per case with report.json and numbered folders for each attempt. An empty directory shows the empty state. Review mode is read-only. Use a private Sprite for real investigations.

## Provision the demo once

1. Follow [the Phase 0 runbook](phase0/SETUP.md) from the repository root. Use flyctl 0.5.34+ and [Sprites 2](https://docs.fly.io/sprites/sprites-2/overview). Confirm the Box probe, the two grants, the golden lab checkpoint and the network audit. Use the actual checkpoint ID in engine.py if it differs from v1. Keep all three URLs private. Set spending limits appropriate to your [Fly plan](https://docs.fly.io/about/free-plan/).
2. Check the complete inventory including suspended Sprites. Fork the store only if absent and there is a third slot. Do not provision a fourth Sprite.

```bash
ORG=your-org-slug
AGENT=whodunit-agent
LAB=whodunit-lab
STORE=whodunit-store
flyctl sprites list -o "$ORG" --json
flyctl sprites fork -o "$ORG" "$LAB" --checkpoint v1 --name "$STORE" --json
flyctl sprites labels add -o "$ORG" whodunit-box "$AGENT" "$STORE"
flyctl sprites network-policy show -o "$ORG" "$STORE" --json
```

Verify the store inherited deny-all egress. Apply phase0/lab/deny-all.json to the store if necessary. In the dashboard set the Box connector prefix to whodunit- and require the whodunit-box label. Confirm only the store and agent are listed. This demo uses a dedicated Box account because the connector has account-wide read and write access. Keep all keys in Fly's connector setup. Restrict any OpenRouter connection to the agent.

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

Open the authenticated URL as an admin. Use **Back up and check now** before any updates. Wait for two passes before changing plugins on the demo store. For a later test, change the demo plugins and use the button again. Use **New case** for a complaint to take a fresh backup and investigate it. The command-line equivalents are below.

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

## Limits and verification

This is a private, single-store hackathon demo. It tests one item and at most one coupon. It supports simple products and fully specified variations, English WooCommerce block checkout, plain permalinks, a fictional US guest and cash on delivery. A shipping zone must cover the test address for physical products. A coupon must be usable by the guest and reduce the cart price. Email-restricted codes are skipped. A failure to establish a repeatable control prevents attribution. Mail is blocked. No real customers, banking credentials, arbitrary sites or multisite are supported. Added plugins and changed versions are candidates. A same-version file change is outside detection coverage. The demo inventory expects the standard wp_options table, one versioned plugin per folder and a versioned theme. Missing or changed schema signals are warnings. Deferred or data-only migrations may be missed, so never treat a successful lab reversion as approval for a production downgrade. The SQL dump and PHP execute inside the disposable lab. Checksums catch transfer errors but do not authenticate a malicious backup. Keep the Box account and both trusted Sprites private.

The demo setup in `store/` and `phase0/` creates sample products for provisioning. Investigations do not read the provisioning fixture. In the live check, the same latest database passed twice under the earlier plugins and twice under the updated plugins. Those original updates caused no observed failure. The published plugin interaction, deliberately induced regressions and their limitations are recorded in the engineering report.
