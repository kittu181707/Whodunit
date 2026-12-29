# Whodunit

A small shop can lose orders all night after a plugin update. Rolling back the whole shop can erase new orders. Whodunit replays checkout in an isolated WooCommerce copy, compares changes one at a time and gives the owner a report with recordings. No experiment writes to the store.

> Your checkout broke last night. By breakfast, the case is solved.

## What runs where

| Private Sprite | Work | Access |
| --- | --- | --- |
| whodunit-store | A disposable shop with four products, SAVE10, three fictional past customers and their orders | Box connector, general egress denied |
| whodunit-agent | FastAPI board, model decisions, case memory, scheduling and evidence | Box connector, optional OpenRouter, native exec and restore grants to the lab |
| whodunit-lab | MariaDB, WordPress, WooCommerce and Playwright | No connectors, deny-all external egress |

The store sends a SQL dump, a ZIP of plugins and active theme, then a manifest with versions, active plugins, hashes and schema observations to Box. The agent takes the latest complete backup and the preceding good control. It checks file sizes and hashes, rejects unsafe ZIP entries and sends a compressed bundle via the native execution grant. The lab independently checks the golden WooCommerce and theme files before reusing them. It loads the database and checks runtime versions, plugin versions and activation before visiting the loopback checkout. Every attempt starts with a fresh disk restore. Recordings, screenshots and PHP errors leave the lab before the next restore.

**The board** accepts a complaint and shows the control, three or four suspects, the latest checkout, previous reversions, available videos, exact version changes and links to the original Box evidence. An owner can open the last patrol independently of the case history. Only the verifier can mark a checkout as passing.

**The planner** classifies the complaint, picks the next single reversion from permitted IDs and drafts a short owner note. A keyword check catches obvious payment and discount misclassifications. The deterministic verdict is displayed separately. A local Qwen3 0.6B model was used for the live demo. A single [OpenRouter connector](https://docs.fly.io/sprites/sprites-2/connectors) is detected automatically and tried first with [free routing](https://openrouter.ai/docs/guides/routing/routers/free-router). That path has not been verified live. A connector sends the complaint and compact observations to the model provider. Plugin source, SQL and logs never enter the model prompt. Without an available model the app labels the scripted fallback.

**The experiment budget** is 12 individual browser attempts. A healthy patrol uses two and opens no case. For an owner complaint the known-good copy must pass twice and the latest must fail twice at the same step. Otherwise the agent reports that it could not reproduce the regression or that results are inconclusive. A previous conviction in Box moves that plugin to the front. Each changed version is reversed separately, twice, keeping the latest database. One successful reversion implicates one update. Two successful reversions implicate an interaction, provided all other reversions preserve the failure. This inference assumes one consistent fault and no higher-order or masking behavior. A changed failure step, flaky result or unsupported comparison stops the investigation. The agent never applies a fix.

## Run locally for development

Use Python 3.12. The test suite needs only the standard library. Synthetic tests cover every single update and pair among three and four candidates. They do not constitute a live conflict.

```sh
python -m unittest discover -s tests -b
python -m pip install -r requirements.txt
WHODUNIT_REVIEW=/absolute/path/to/cases python -m uvicorn server:app --host 127.0.0.1
```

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

3. Install the official WordPress packages and capture the two snapshots. This is initial fixture setup on the demo store only. These three routine plugin updates are a control exercise. The folder label “broken” does not assert an observed failure.

```bash
python ops/deploy.py store --org "$ORG" --with-fixtures
flyctl sprites exec -o "$ORG" -s "$STORE" --no-port-forward -- bash -lc '
  set -eu
  cd ~/whodunit/site
  wp config set WP_HTTP_BLOCK_EXTERNAL true --raw
  wp eval-file ../app/store/seed.php
  wp plugin install "$HOME"/whodunit/app/fixtures/good/*.zip --activate --force
  cd ../app
  python3 -m store.backup good
  python3 -m store.backup broken --upgrade fixtures/broken/*.zip
'
```

For later snapshots use `python3 -m store.backup current` in the store's app directory. To measure migrations take the good backup immediately before the update batch and use the upgrade flag with one ZIP per plugin. Each backup stays under 49 MB per file. A completed snapshot becomes available when its manifest lands.

4. Deploy the agent. The optional [local model](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) uses a pinned 639 MB download with SHA-256 verification. Omit the local-model step to use only the connector or the scripted fallback.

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

Open the authenticated URL as an admin and use **New case**. For a terminal run use the following command.

```bash
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- "$ROOT/.venv/bin/python" "$ROOT/app/casebook.py" --complaint "Coupons stopped working"
```

5. Set up [nightly patrol](https://docs.fly.io/sprites/sprites-2/automations). Run once while paused. Wait for the latest finished timestamp and a zero exit code before resuming.

```bash
flyctl sprites automations create -o "$ORG" "$AGENT" nightly --paused --after sleep_if_woken --cron '15 2 * * *' --timezone Asia/Kolkata --exec --timeout 25m -- "$ROOT/.venv/bin/python" "$ROOT/app/casebook.py" --nightly
flyctl sprites automations run -o "$ORG" "$AGENT" nightly
flyctl sprites automations get -o "$ORG" "$AGENT" nightly --json
flyctl sprites automations resume -o "$ORG" "$AGENT" nightly
```

Patrol reads the latest available Box backup. Taking a new store snapshot is a separate action. Use `flyctl sprites automations pause -o "$ORG" "$AGENT" nightly` to conserve the remaining trial. A lock prevents concurrent restores. Retry an interrupted Box upload with `casebook.py --refile CASE_ID` on the agent for a report marked Archive pending.

## Limits and verification

This is a private, single-store hackathon demo. It expects the seeded virtual product, plain permalinks, USD, guest billing, an unchanged loopback fixture, and cash on delivery. Mail is blocked. No real customers, banking credentials, arbitrary sites or multisite are supported. Only plugin folders with existing version changes are candidates. Missing or changed schema signals are warnings. Deferred or data-only migrations may be missed, so never treat a successful lab reversion as approval for a production downgrade. The SQL dump and PHP execute inside the disposable lab. Checksums catch transfer errors but do not authenticate a malicious backup. Keep the Box account and both trusted Sprites private.

The live control and updated backups each passed twice with a $12.00 notebook, $1.20 off and a $10.80 order confirmation. The scheduled patrol also passed twice. There was no live failing pair to attribute. The teammate's separate conflict is outside this repository. No real failure or fix recording is claimed.
