# Engineering report

What was measured, how, and what is still unproven. The [README](README.md) explains the product and the [setup guide](docs/setup.md) explains how it behaves.

Earlier one-off test scripts and raw logs were removed from the current tree. They remain in the history at [cc70aff](https://github.com/kittu181707/Whodunit/tree/cc70aff).

## Status

| Area | State |
| --- | --- |
| Investigation, Box evidence, nightly patrol, board | Ran live on three Fly Sprites |
| A published conflict between two real plugins | Found live by the agent |
| Owner-approved repair of the demo store | Done live, with a fresh check afterwards |
| Current release, 31 December | Deployed. Guest checkout with a requested product and coupon passed in the lab. No full fault investigation has been recorded on this release yet |
| Self-service shop connection, 1 January | Full cycle passed locally on real WordPress 7.2 and WooCommerce 11.4.1 and 10.9.1, with real browser checkouts. Box and the Fly restore command were replaced by local stand-ins. Not yet run on Fly |
| Real merchants, real payments, busy stores | Not tested |

## Live results

All orders were cash on delivery with fictional customers. Elapsed time runs from the start of the investigation to the verdict. For the patrol and the repair check it also includes taking the backup. These runs used the 30 December release.

| Run | Checkouts | Mean restore | Elapsed | Result |
| --- | ---: | ---: | ---: | --- |
| [Published conflict](docs/evidence/published.json) | 8 | 3.0 s | 242 s | Both plugins identified |
| [Hidden fault among six plugins](docs/evidence/blind.json) | 12 | 2.9 s | 246 s | Right plugin found |
| [Two separate faults](docs/evidence/independent.json) | 8 | 3.0 s | 163 s | Inconclusive, nobody blamed |
| [Scheduled patrol of the demo store](docs/evidence/patrol.json) | 6 | 3.3 s | 173 s | Faulty update found |
| [Check after the approved repair](docs/evidence/post-check.json) | 4 | 3.0 s | 102 s | Healthy, database unchanged |

**Published conflict.** A [WordPress.org report](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/) describes FAZ Cookie Manager and Mailchimp for WordPress blocking guest checkout. We chose the packages and settings. The agent was given no culprit, trial order or expected result. It reproduced the failure twice, then restored checkout twice by removing either plugin alone. A separate [fixed set of eight trials](docs/evidence/replay.json) gave the same answer ([failure screenshot](docs/evidence/replay.png)). This shows that the two don't work together in this setup. It doesn't show which plugin should change.

**Hidden fault.** The script generated the plugins, picked the fault at random and recorded a salted hash of the answer before the first checkout. The [evidence test](tests/test_evidence.py) recomputes that hash and compares the answer with the finding.

**Approved repair.** The patrol case led to one owner-approved change on the demo store: the plugin went back to its earlier version. The database hash matched and all three earlier orders were still there.

**Interrupted repair.** On a disposable shop the process was killed before the file exchange, right after it, while waiting for the check, and during recovery. Each time the original files were restored with the database and orders unchanged. Losing the whole host was not tested.

## Search benchmark

[The driver](ops/compare_search.py) runs 430 simulated fault patterns through the real search code without a browser or a model. It measures the search logic, not accuracy on real shops.

| Pattern | Cases | [12 checkouts](docs/evidence/benchmark-12.json) | [36 checkouts](docs/evidence/benchmark-36.json) |
| --- | ---: | --- | --- |
| One bad plugin among 2 to 16 | 48 | 48 exact | 48 exact |
| One bad plugin among 64 | 64 | 64 inconclusive | 64 exact |
| Two plugins that clash, among 3 to 16 | 151 | 3 exact, 148 partial | 151 exact |
| Two separate faults, among 3 to 16 | 151 | 151 inconclusive | 151 inconclusive |
| Flaky results or too few checkouts | 16 | 16 inconclusive | 16 inconclusive |
| **Wrong plugin blamed** | | **0** | **0** |

"Partial" means it found one change that fixes checkout but did not name the partner. The default limit is 12.

```sh
PYTHONPATH=. python ops/compare_search.py --budget 12
PYTHONPATH=. python ops/compare_search.py --budget 36
```

## Design decisions

- **Today's data, yesterday's code.** Every trial uses the latest database. Only plugin files change, so new orders are never discarded.
- **Two matching runs.** A finding needs two failures at the same step and two passes after the fix. Single runs only steer the search.
- **The browser decides.** The model reads the complaint and ranks suspects. It can't run commands, set the verdict or approve a repair.
- **One cart per case.** Every checkout uses the same product, coupon and expected totals. If the owner named a product or coupon, the tested cart must match it.
- **The lab knows nothing.** It holds no keys, has no connectors and can't reach the internet. A checkpoint restore removes everything between trials.
- **Repairs stay separate.** Only the owner can approve one. The demo store allows a single version change with no known database migration. A connected shop restores its own earlier files, which must match the fingerprint the site recorded while that version was active.
- **A shop sends code, not data.** The copy has no orders, customers or settings. That protects the owner and limits the test.

## Reproduce

```sh
python -m unittest discover -s tests -b
node --test tests/board.test.js
python -m ops.assess_replay docs/evidence/replay.json
```

The live checks need the private Sprites. See the [operator guide](docs/operator.md#live-checks).

To stage the demo fault on the disposable store, copy `demo/` to `~/whodunit/showcase/demo` and `demo/paper-house` and `demo/guest-offers` into its `wp-content/plugins`, then activate both. Set the `paper_house_hostname` option to the store's private hostname. From `~/whodunit/app` run `PYTHONPATH=. python3 ../showcase/demo/pair_host.py "$PRIVATE_HOST"` once. Take a passing backup from the board, then run `PYTHONPATH=. python3 ../showcase/demo/regression.py`. The investigator never sees this code.

## Limits

- No independent merchant has connected a shop yet.
- Faults that depend on a connected shop's plugin settings are not reproduced.
- Guest checkout with cash on delivery, one item and at most one coupon, in the English block checkout.
- Theme, WordPress, PHP and settings changes are reported but not diagnosed.
- A fault that appears only sometimes can escape two matching runs.
- A checkout that works in the lab is evidence, not a guarantee for a live shop.
- SQL and PHP from the backup run inside the lab, so it isn't suited to actively hostile code. Connected shops are not reviewed first. The sealed network and the checkpoint restore limit the damage to a wasted or misleading run.
