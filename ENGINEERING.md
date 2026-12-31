# Whodunit engineering report

## Changes since the final validation

On 31 December 2026 the agent and store maintenance tools were deployed to the private Fly Sprites. The [disposable WooCommerce lab](docs/validation/detective-lab.txt) completed guest checkout with the requested product and coupon. Missing, partial and duplicate product names and a missing coupon stopped before checkout. The lab checkpoint was restored. No repair was applied in this round.

On the deployed dashboard, Chromium played both recordings from saved case 65e3, checked navigation and alignment at nine widths from 320 to 1440 pixels, and confirmed three unrelated complaints returned HTTP 422 without opening a case. These are playback and routing checks. The original case predates this release.

The current suite ran 164 Python tests on Windows with one platform skip. The skipped lock test passed on Linux. All 26 board tests passed. Running the frozen tests from 47915f4 separately left four outdated expectations about attempt counts, interaction evidence and the verdict after a failed control.

| Change | Checked how |
| --- | --- |
| Complaints are accepted by buying words, even when email, login or a newsletter plugin is mentioned | [Unit tests](tests/test_scope.py) with accepted and refused examples |
| The requested cart must match before a case can support a repair or a reference | [Unit tests](tests/test_named.py). The lookup in [catalog.php](lab/catalog.php) also ran against WooCommerce 11.4.1 on WordPress 7.2 and PHP 8.3 with valid, missing, expired, used-up, restricted and minimum-spend coupons, and unpublished, unpriced, out-of-stock and variable products. That was a local shop without the browser checkout. |
| The same cart is checked after a failed control. Two failing configurations leave the cause inconclusive | [Unit tests](tests/test_detective.py) |
| The model extracts details and ranks suspects from [clues](clues.py) | [Unit tests](tests/test_planner.py) with valid, invented and hostile replies. No live model call was made. |
| With four changes, a confirmed prime suspect ends the search in 8 attempts instead of 12 | [Unit tests](tests/test_detective.py) and the selector benchmark below |
| A PHP fatal error in one plugin is tested before a large batch is split | [Unit tests](tests/test_clues.py), including a misleading log for each of eight culprits |
| Trial summaries work up to 36 attempts | [Unit tests](tests/test_planner.py) |
| A board refresh can no longer make a scheduled patrol fail to start | [Unit test](tests/test_lock.py) of the shared read lock |
| Detective board with suspect cards and side-by-side recordings | [Node tests](tests/board.test.js) and live Chromium playback. A comparison requires two consistent failures and two verified passes for the same remedy. |

The benchmark files for the current selector were regenerated. Every verdict stayed the same. Only attempt counts for 3, 4, 8 and 16 changes moved.

## Final validation

Reviewed 30 December 2026 from [dc3dcbc](https://github.com/kittu181707/Whodunit/commit/dc3dcbc), after the requested df76feb baseline. [fd98fce](https://github.com/kittu181707/Whodunit/commit/fd98fce) covers the selector, file comparison and live research runner. [79d1a3b](https://github.com/kittu181707/Whodunit/commit/79d1a3b) covers owner controls, supervision, importer, alerts and conversations. [5a1e409](https://github.com/kittu181707/Whodunit/commit/5a1e409) covers older references, the generated build test and delivery evidence. The older results below describe earlier revisions. The following classifications apply to the private demo.

### Coverage and limits

| Requirement | Status | Observation |
| --- | --- | --- |
| 1. Nonterminal approval | Partially implemented | [Launcher](ops/launch.py), [local API](ops/console.py) and [owner view](ops/web/owner.js) ran on Windows using existing Fly access. The live feed returned two verified decisions. A fresh end-to-end shop change from this app is unverified. |
| 2. Interrupted repair | Partially implemented | [Four forced stops and a locked exchange](docs/validation/crash.txt) passed on the disposable Sprite. [Desktop restart](tests/test_guardian.py) used controlled remote responses. Complete host loss is unsupported. |
| 3. Independent third-party incident | Verified | [Live agent case 75a2](docs/validation/published.json) selected and ran its own experiments, repeated the failure and verified two lab remedies. One public incident, no third-party shop access. |
| 4. Search and budget | Verified | [Selector](detective.py), [resource settings](casebook.py) and [benchmark](ops/compare_search.py) were compared across three 430-case runs below. General accuracy remains unknown. |
| 5. Same-version code | Verified | [Comparison](snapshots.py), [unit checks](tests/test_final_search.py) and [eight real checkouts with generated builds](docs/validation/content.json). Same-version automated repair is unsupported. |
| 6. Compatibility and data | Partially implemented | [Guard](store/maintenance.py) and [journal](store/repair.py) compare the full database, HPOS order rows, runtime and code. The lab blocked a competing writer. Online changes to a busy shop, unknown migrations and delayed migrations are unsupported. |
| 7. Proactive alerts | Verified | [Windows display](docs/validation/notification.json) and [delivery logic](ops/desktop.py) were tested separately. Requires opt-in and a running owner process. No always-on remote notification service. |
| 8. Authorized onboarding | Partially implemented | [WordPress UI](tests/live_wp_admin.py), [software verification](onboarding.py) and [reconstructed checkout](docs/validation/export.txt) passed on authorized staging. Package review and transfer remain operator tasks. |
| 9. Persistent companion | Verified | [Conversation logic](companion.py) and [private API](server.py) recovered verified repair history and a linked order answer after an agent service restart. Bounded topics and local persistence only. |
| 10. Regression and live verification | Partially implemented | Windows, Linux, Chromium, mobile widths, native connectors and restoration ran. A real new approval through the desktop app and full host failure were not exercised. |
| 11. Reproducible report | Verified | This section, [README](README.md), [operator guide](docs/operator.md) and [evidence](docs/validation) separate live, generated and offline observations. |

### Owner access and recovery

The original path required starting the local console and supplying case details. The [Windows shortcut](ops/install-owner.ps1) opens a loopback app under the existing authorized owner's account. The owner selects an eligible case, reads the exact version change, failure step, repeated trials, expiry and fingerprint, confirms maintenance conditions, then confirms the specific action. Store-side checks re-read the Box reference and current manifest at approval. Only a single active, reviewed, migration-free version change on the dedicated demo Sprite qualifies. Same-version changes, removals, additions, partial searches, generated tests and imported scenarios cannot be applied. The model receives no shell or approval privilege. The local fallback remains available.

The Windows launcher started and quit cleanly using the shortcut's Python environment and temporary preferences. The live [owner screen](docs/validation/owner390.png) read the previously authorized journal 65e3, which pointed to post-check 3641 with an unchanged database. Tested at 1280, 390 and 320 pixels. [Chromium decision tests](tests/browser_owner.py) used a stand-in operator for cancel, reject, exact approval, status and recovery. No new change to the shop was authorized for this pass. Prior approved repairs are described separately below.

SQLite records the exact local decision before dispatch. After an interrupted process, the owner app reconciles running jobs against the store's separate journal. A matching approval, case, plugin, fingerprint and known phase are required. It can restore the original code and request a new checkout. It never repeats approval. Missing evidence, a failed connection or mismatched state pauses the job. The manual fallback still requires the operator to inspect the journal. The Windows account and Fly profile remain the trust boundary. Other local processes are trusted. No multi-user or public approval endpoint is provided.

The store uses short MariaDB read locks over the demo tables during file exchange, with a two-second lock wait and 90-second client watchdog. Writers must already be paused. Checks cover the SQL dump, schema, PHP, WordPress, HPOS order count and digest, plugin and theme contents and both directories. The final result is persisted only after the closing checks. A changed order blocks further automatic changes. Locks do not span the browser run. No repair imports an old database.

[Disposable lab output](docs/validation/crash.txt) records one pre-existing order before the initial recovery test. A deliberately broken test plugin failed at coupon application. Restoring the original files yielded two passing checkouts, bringing the count to three. SIGKILL before exchange, immediately after exchange, while awaiting verification and during recovery each left the full SQL dump and three order rows unchanged after recovery. A competing write timed out. A separate locked recovery matched runtime, files, schema, SQL and all three orders. The fixture used the lab table lock in place of the store-only location gate. The private demo's separate read-only checks before and after showed three orders and the same dump digest beginning `e37fa3ee8083`. Tests never changed its WordPress files or data.

### Live diagnosis and same-version evidence

For the [published incident](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/), [the new runner](tests/live_published.py) retrieved the checkout-qualified demo reference from Box and supplied reviewed package bytes and the documented integration setting to a disposable copy. Package selection and environment setup were deliberate. No trial order, observations or culprit were supplied to the investigator. The normal planner and verifier ran on the deployed dc3dcbc agent. The later changes to large-batch routing were not needed for this two-plugin case.

[Case 75a2](docs/validation/published.json) took 242.24 seconds for investigation, excluding setup and filing. OpenRouter returned two free Nemotron models recorded in the report. Both control attempts placed orders. Both runs with FAZ Cookie Manager 1.27.0 and Mailchimp for WordPress 4.14.0 together failed at Add to cart. Removing Mailchimp alone passed twice. Removing FAZ alone passed twice. Each trial started from the lab checkpoint. The report and all 24 evidence objects were checked through the Box connector under a separate Published namespace. The earlier fixed matrix and offline replay remain independent evidence. These results support a compatibility finding in this configuration and do not establish vendor responsibility or a safe live uninstall.

[Blind content test](tests/live_blind.py) used two generated plugins, each at 1.0 in both builds. A randomly assigned fee changed checkout, and the target was committed before the first attempt. The [record](docs/validation/content.json) shows two controls, two failures, two passes reverting one plugin and two failures reverting the other. The selected slug matched the sealed target in 168.72 seconds. The original fixture log inherited a source check label from the real demo snapshot. That label did not qualify the generated files. The harness now clears it, and the recorded log retains a correction. The eight observations were measured live. Only the label fix was made afterward.

The detector compares file paths and bytes, ignoring ZIP timestamps, ordinary logs, temporary artifacts and selected cache data. PHP and other code remain visible in cache directories. These exclusions are heuristics. Generated code can still look like an update, and configuration stored as ignored cache data may be missed. This is why same-version changes remain investigation-only.

### Reproducible selector benchmark

The [same driver](ops/compare_search.py) ran against the old checkout and current code. Each column contains 430 synthetic scenarios. All three JSON files matched a fresh rerun. The model is disabled in this simulation. Counts measure algorithm behavior on specified outcomes, not browser reliability or population accuracy.

| Scenario | [dc3dcbc, 12](docs/validation/previous.json) | [Current, 12](docs/validation/default.json) | [Current, 36](docs/validation/extended.json) |
| --- | --- | --- | --- |
| Single fault, 2 and 4 changes | 6/6 exact | 6/6 exact | 6/6 exact |
| Single fault, 5 to 8 changes | 26/26 exact | 26/26 exact | 26/26 exact |
| Single fault, 16 changes | 8/16 exact | 16/16 exact | 16/16 exact |
| Single fault, 64 changes | 0/64 exact | 0/64 exact | 64/64 exact |
| Original 106 single faults, excluding 2 and 4 | 34 exact, 72 inconclusive | 42 exact, 64 inconclusive | 106 exact, 0 inconclusive |
| Attempts for those 106 | 1,238 | 1,222 | 1,786 |
| 151 pair interactions, 3, 8 and 16 changes | 3 exact, 92 partial, 56 inconclusive | 3 exact, 148 partial | 151 exact |
| Attempts for interactions | 1,780 | 1,652 | 3,737 |
| 151 independent pairs | 151 inconclusive | 151 inconclusive | 151 inconclusive |
| 8 intermittent latest results | 8 inconclusive | 8 inconclusive | 8 inconclusive |
| 8 cases capped at 4 attempts | 8 inconclusive | 8 inconclusive | 8 inconclusive |
| Wrong attributions observed | 0 | 0 | 0 |

Partial means a real remedy under the simulation's rules without full identification of the interaction. A routing observation can be single when repeated splits will not fit. It cannot qualify a remedy. Control, latest, individual remedies and a claimed joint result still require repeats. Extra budget can fund a complementary search. The budget is an upper bound, with an even `WHODUNIT_ATTEMPTS` from 2 to 36 and default 12. The live limit was not raised. A 64-plugin batch remains unresolved at the default. Intermittence here is only a disagreement at the fourth attempt. A different intermittent pattern can escape detection.

Reproduce with Python and a clean directory for the old tree from the repository root.

```sh
mkdir ../whodunit-previous
git archive dc3dcbc | tar -x -C ../whodunit-previous
PYTHONPATH=../whodunit-previous python ops/compare_search.py --budget 12
PYTHONPATH=. python ops/compare_search.py --budget 12
PYTHONPATH=. python ops/compare_search.py --budget 36
```

### Owner experience, onboarding and checks

- **Delivery**. One owner-authorized local test reached the Windows display callback with the dashboard closed. A repeated ID was suppressed, and notifications were left off. [Tests](tests/test_guardian.py) cover disabled, confirmed, attempted, unsuccessful, repeated and interrupted delivery, including recovery after a feed failure. The owner app polls every five minutes when enabled. A reserved event is not resent after an uncertain handoff, so an alert may be missed. Confirmation means display, not that the owner saw it. Browser alerts are separate.
- **Access levels**. A URL permits one public availability check. The authorized [WordPress exporter](wordpress/whodunit/whodunit.php) creates a limited catalog scenario. A fully paired deployment also has the private backup path, current database, code and a checked reference. Only the authorized demo can use an individually approved exchange. No URL or export grants repair permission.
- **Staging**. A temporary administrator on the separate disposable WordPress installation installed the exporter through the admin UI and authorized two downloads. Each contained two products, one general offer and three software fingerprints. Both reviewed package sets matched. The board preview used a local file without a POST. The checkpoint was restored and zero temporary QA users remained. A separate [live export and reconstruction](docs/validation/export.txt) placed an order at 48.40 from 55.00, with matching receipt. A modified archive failed the unit check. The new format was not sent through a second full merchant transfer. Earlier end-to-end transfers are documented below. Fingerprints bind reviewed bytes to an unsigned export, so ownership, trust and provenance still require human review.
- **Memory**. On case 3641 the live agent recalled verified repairs 65e3 and 0d96. The follow-up about preserved orders cited 65e3 and reported the matching full database. That older receipt did not contain a separate order count. The discussion survived browser reload and agent service restart. History is scoped to the paired store or exact scenario origin. Local discussion is limited to 24 turns per case. The default list shows 50 cases. An older referenced case can be loaded directly, covered with 52 reports.
- **Interfaces**. The private [desktop board](docs/validation/overview.png) and [mobile board](docs/validation/mobile.png) were exercised at 1440, 1280, 1024, 820, 768, 430, 390, 360 and 320 pixels in Chromium. Checks included alignment, the case archive, scenario separation, navigation, recordings, pagination, alerts and the connection dialog. The final read-only pass had no page errors or POSTs. These were browser viewports on Windows, not physical mobile devices.
- **Regression**. `ruff check .` passed and `ruff format --check .` reported 80 formatted files. `python -m unittest discover -s tests -b` ran 140 tests with OK. `node --test tests/board.test.js` reported 22 passed, zero failed or skipped. Both JS files passed syntax checks. `python tests/browser_owner.py` passed both decision paths with a local test operator. `python -m ops.assess_replay docs/extension-replay/report.json` solved the earlier eight recorded attempts offline. See [live commands and permissions](docs/operator.md#reproduce-the-engineering-checks).
- **Fly**. The final sampled cumulative usage estimates before credits were 13¢ of 25¢ on the agent, 22¢ of 40¢ in the lab and 6¢ of 15¢ on the store. These counters may lag. They do not measure the incremental cost of one checkout. No billing setting or cap was changed in this review.

### Hack-mas alignment

The [official requirements](https://fly.io/hackmas/) call for a personal agent living on a Sprite and using a connector. Those technical requirements were verified. The private agent keeps the owner's checkout history, runs investigations on a separate restorable Sprite and follows up on repairs. [Native connectors](https://docs.fly.io/sprites/sprites-2/connectors) handle the Box evidence archive and the OpenRouter planner. Public sharing, a demo, a code link and a short description for submission remain unverified and outside this engineering pass. The stated deadline is before midnight PST on January 1, 2027. No public judge access or production readiness is asserted.

## What the agent does

An owner reports a coupon or checkout failure. The private agent selects the last checkout-verified backup, keeps today's data constant, repeats the failure and tests the smallest available plugin changes. A free OpenRouter model or local Qwen can select a permitted next action, and the verifier checks amounts and order completion. Replays never contact the original checkout. The board can answer bounded questions about changes, tests, earlier matching cases and remedies from the loaded reports. A previous diagnosis changes search order only.

The implementation started from commit 24afe3f. Commit e7548aa introduced the detection, planner, demo and recovery components. See [detective.py](detective.py), [snapshots.py](snapshots.py), [casebook.py](casebook.py), [store/repair.py](store/repair.py), [sitecheck.py](sitecheck.py), [planner.py](planner.py) and [static/board.js](static/board.js).

## Reproduction on an authorized test store

Use the three private Sprites and the provisioning instructions in the [setup guide](docs/setup.md). The store uses fictional customers and COD. Keep all unrelated traffic and background updates paused during a repair. The original shop used for this run is Paper Trail Supply, an original WooCommerce storefront. It is separate from any third-party merchant.

1. Put the demo directory at ~/whodunit/showcase/demo on the disposable store. Copy demo/paper-house and demo/guest-offers into its wp-content/plugins while absent. Activate both using WP-CLI. Set the paper_house_hostname option to the Sprite's private URL hostname. From the store app directory run `PYTHONPATH=. python3 ../showcase/demo/pair_host.py "$PRIVATE_HOST"` once with the exact private hostname so WordPress builds external asset links before plugin loading. Keep the database home and siteurl values on loopback for the lab. Pair the agent URL setting with this store and check the board's connected URL. Deployment of agent and store code alone never installs a fault.
2. Use Back up and check now and confirm the latest unmodified checkout passes twice. Inspect the private Box check and trial receipts. Open the store at desktop and mobile widths. The CSS artwork illustrates the stationery collection. Product names, stock, links, cart and prices come from WooCommerce.
3. For this exercise only, from the disposable store's ~/whodunit/app directory run `PYTHONPATH=. python3 ../showcase/demo/regression.py`. The demo update changes how an unset membership restriction is interpreted. Its local observation records before and after schema checks. This fixture is excluded from the agent deployment. It is a deliberate regression, independent of the diagnosis code.
4. Open New case and describe a guest coupon rejection. Inspect videos, versions, trials, model IDs and the recorded expected totals. A result can be inconclusive. Never infer a diagnosis from the example complaint or stimulus.
5. For another test, manually supply a compatible update batch to the isolated store. Never use the operator workflows on a production shop. Use an independent Box workspace for another store. A public URL cannot supply its SQL, version history or permission to modify it.

## Repair boundary

The board presents lab-validated alternatives. The owner can use the [Windows app](docs/operator.md#windows-owner-app), local browser console or CLI. All call the same Linux maintenance code on the store. The model cannot use either interface. The backup TCP service accepts no maintenance commands. A trusted operator must review compatibility and stop writers first. The CLI below uses existing Fly access. Use the actual case ID, slug and full reviewed digest printed for this proposal.

```sh
python ops/owner.py --org "$ORG" prepare "$CASE" "$SLUG"
python ops/owner.py --org "$ORG" status "$CASE"
# Only after explicit owner approval
python ops/owner.py --org "$ORG" approve "$CASE" "$DIGEST"
# To decline a pending plan instead
python ops/owner.py --org "$ORG" reject "$CASE" "$DIGEST"
# After interruption inspect status first. Recover an unfinished exchange only.
python ops/owner.py --org "$ORG" recover "$CASE" "$DIGEST"
```

The operator must trust the Box account, store and agent. The digest binds the evidence and state, and Fly operator access provides authorization. Preparation verifies two failing latest runs, matching control and individual repair receipts, the exact Box pair, unchanged schema, a recorded migration-free update, database and archive hashes, and PHP and WordPress versions. It prepares one directory outside the web root. New plugin removal, ambiguous migrations and unconfirmed pairs cannot be applied. Plans expire after 30 minutes. Rejection, reuse, content drift or changed business data block approval. The operator wrapper calls a fresh isolated checkout after an atomic directory exchange. A failed check or changed database requires recovery or intervention. The store retains a journal and the original directory. Recovery means the pre-repair code is back, which may still have the original defect. Recovery does not establish business health.

The CLI never imports a historical database. The guard compares a complete SQL dump including legacy or HPOS tables. A difference requires review even if a legitimate order caused it. This demo assumes an idle store with trusted code. It cannot rule out delayed migrations, concurrent writes, malicious plugins or host outages. Desktop restart supervision is limited to known demo operations. Production recovery is uncertified. A failed connection requires journal review. If the operator process dies before verification, use status and recover. The runner has no independent payment, inventory settlement or real customer email integration.

## Evidence and measurements

Run `python -m unittest discover -s tests -b`, `node --test tests/board.test.js`, `ruff check .` and `python ops/benchmark.py` on the developer machine. In a full agent checkout with PYTHONPATH=. and the agent virtual environment, run tests/live_regression.py with argument 1 or 2 only against the disposable lab. Run tests/live_workflows.py for a separate catalog and quantity test and the mixed-case email issue. Pass local report directories to ops/benchmark.py to measure existing observations. Synthetic test runs are marked and kept out of baseline selection.

| Sample | Browser attempts | Retrieval s | Mean restore s | Elapsed s | Files | Local evidence bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Synthetic new plugin, real lab | 6 | 4.66 | 2.87 | 185.04 | 18/18 | 7,029,659 |
| Synthetic interaction, real lab | 8 | 4.26 | 2.88 | 219.88 | 24/24 | 9,271,841 |
| Working storefront, fresh Box snapshot | 4 | 6.44 | 3.19 | 107.86 | 12/12 | 4,537,645 |
| Deliberate guest coupon update on the private store | 6 | 6.44 | 3.13 | 168.85 | 18/18 | 7,531,043 |
| Owner-approved file exchange, fresh post-check | 4 | 7.55 | 3.22 | 102.51 | 12/12 | 4,797,732 |

The earlier Windows run passed 122 Python tests and 16 Node board tests. Ruff lint and formatting checks passed. The browser decision flow also passed in Chromium with a test operator. Six recovery tests additionally ran under Linux on the store Sprite with temporary fixtures. No storefront changes are made by those unit tests. Application logic, live browser runs and generated failure sets are reported separately. The selector benchmark used 0.0312 seconds of local process CPU in one run, excluding imports. At the earlier benchmark the Fly agent counter showed 8 of its original 10 cent cap and the lab 12 of 40 cents at the sampled time. These are delayed cumulative counters for the demo environment, including other work, and not a per-case price.

Each row is one run. Elapsed time includes retrieval and the investigation through reporting, excluding final Box archival. Synthetic elapsed time includes fixture setup. Restore times include lab wake and checkpoint restore, excluding data transfer and browser work. The working storefront snapshot took 11.1 seconds. Both randomized faults were correctly identified in the two generated cases. The interaction passed separately after removing each participant. The control removed both. Temporary synthetic recordings stayed on the agent. The private owner workflow archives videos, screenshots, PHP logs, reports and checks in Box. A fresh public page check for example.com returned HTTP 200 from the deployed agent in 73 ms with no checkout. No compute billing or controlled rebuild comparison was inferred from wall time.

In the selector simulation each candidate is the sole failing plugin once. The linear comparator starts with four control/latest runs, then tests candidates twice in order and stops at the first successful repair or attempt 12. The halving strategy identified 26/26 with five to eight changes vs 16/26 linear. It used 278 attempts vs 264 linear. At 16 changes it identified 8/16 vs 4/16. At 64 it exhausted the budget on all 64 vs four linear successes. Across 106 synthetic single faults that is 34 correct, 72 inconclusive and zero observed false attributions. No production accuracy estimate follows. Competing failures, wrong baselines and intermittent behavior are separate tests.

## Operator evidence

The browser submitted a complaint for case 20261230T113851Z-0d96. The store snapshot took 8.04 seconds. From the backup the lab selected a Desk calendar, observed 18.00 before coupon and 16.20 after a 1.80 discount in the store currency. The control passed twice, the changed plugin failed at coupon application twice and its isolated reversion passed twice. These amounts are historical evidence only. The agent read back all 18 Box artifacts byte-for-byte. No plugin version or price was supplied in the complaint.

The free route returned nvidia/nemotron-3-ultra-550b-a55b:free, nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free and nvidia/nemotron-3.5-lightning:free across accepted model responses for this case. One earlier connector probe returned no usable text. The planner falls back if necessary. The live shop and agent URLs require Fly authorization.

After explicit approval for this case, the operator exchanged the Guest Offers 1.1.0 directory for the tested 1.0.0 directory. Post-check 20261230T114300Z-5ead captured a fresh backup in 8.31 seconds. Four of four lab trials passed and all 12 artifacts were read back from Box. The store independently confirmed the exact new check became the latest qualified reference, the plugin version was 1.0.0 and the full database digest was unchanged. A separate read-only count confirmed all three completed HPOS orders. This was the first approved demonstration. The later scheduled test repeated the same fault and cannot establish production reliability. The original code and maintenance journal remain outside the web root. Failure recovery was exercised on temporary directories including Linux atomic exchanges, without deliberately applying a failed repair to the shop. No production site or live payment was used.

### Additional journeys and negative evidence

The final cart check waits for WooCommerce to acknowledge each change and opens the cart again. The first implementation reloaded before the write completed and failed its quantity assertion. In the isolated lab the revised check observed HTTP 200 for both changes and quantities 1, 2 and 1 on page loads. The original private storefront returned HTTP 200 and four catalog entries at 1360px and 390px. Its stylesheet initially pointed at loopback on the external hostname. An early host-specific origin setting corrected this and both the home page and CSS returned 200 in a host-header check. The board rendered within 1440px and 390px, played the 1280px-wide failure recording, answered a repair-history question and returned only public observations for an unpaired URL.

[WooCommerce issue 50329](https://github.com/woocommerce/woocommerce/issues/50329) describes mixed-case guest email removing a restricted coupon at order placement. An isolated check created a temporary email-limited coupon on WooCommerce 11.4.1. Both lowercase and uppercase addresses reached matching discounted receipts. The historical defect did not reproduce. This separate test does not change the automated coupon selector. The separate incident below reproduced. No third-party merchant site was modified.

## Published plugin conflict

A [WordPress.org support report](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/) describes a guest checkout problem with two published extensions. We used WooCommerce 11.4.1 in the private Fly lab. The report described 11.0.1. We enabled MC4WP's WooCommerce integration without connecting a mailing account. Each trial started from the same v1 checkpoint. A preliminary restore error required a retry before the complete sequence.

| Installed additions | Guest checkout | Elapsed seconds per trial |
| --- | --- | --- |
| Neither | 2 passes | 22.58, 20.78 |
| FAZ Cookie Manager 1.27.0 and MC4WP 4.14.0 | 2 failures | 45.91, 42.42 |
| MC4WP 4.14.0 only | 2 passes | 25.05, 24.94 |
| FAZ Cookie Manager 1.27.0 only | 2 passes | 28.83, 28.28 |

Timings include restoration, package transfer, activation and checkout. The [failure screenshot](docs/extension-replay/checkout.png) shows the login requirement. The verifier groups the initial guest email field check with the add-to-cart step, so the recorded failure label alone can be misleading. There was already an item in the cart.

The test harness specified the trial matrix. Afterward, [the offline assessment](ops/assess_replay.py) ran the normal investigation engine and response checks against the [recorded observations](docs/extension-replay/report.json). It used each observation once and identified a joint conflict within eight attempts. This shows that removing either addition worked in this configuration. It does not identify which maintainer should change code. This was a direct lab reproduction with offline diagnosis. It did not exercise automatic Box selection or change the paired shop. Added plugins are only removed in the lab. See [reproduction instructions](docs/operator.md#reproduce-the-engineering-checks).

## Follow-up verification

- **Recovery drill** — The first attempt unexpectedly passed after the exchange. The cause remains uncertain. We reset the disposable lab, created the faulty replacement after the healthy run and checked the plugin version, files and active filter. A real directory exchange then caused coupon failure. Restoring the original directory allowed two fresh orders to complete. The earlier lab order remained present. [The drill](tests/live_recovery.py) uses a test decision. No failed repair was applied to the shop. The owner wrapper separately tests recovery and recording a fresh check with a controlled backend.
- **WordPress export** — [The live lab check](tests/live_export.py) invoked the exporter through WP-CLI against WooCommerce, exported two items and one rule and reconstructed the catalog. A generated item went from 67.00 to 58.96 with an 8.04 discount and a matching receipt. The original coupon string was excluded. The deployed ZIP matched the exporter. Local tests used an in-memory Box substitute for the scenario upload. No independent merchant admin session or full merchant transfer was tested.
- **Owner controls** — Live browser testing caught an empty Fly argument in journal reads. After correction, [the console](ops/console.py) displayed the existing verified repair and post-check on desktop and at 360px. A later browser test used a new scheduled incident and a separate approval specific to that exact change. The local browser test exercises cancel, rejection, approval and interrupted recovery with a stand-in operator. It waits for server readiness after an initial connection race.
- **Private agent** — The board loaded at 1440px and 390px, played the failure recording and retained an order-preservation question across reload. Its answer matched the recorded database check. The deployed service restarted and the agent's server, discussion and investigation files matched local hashes. The nightly schedule was enabled. Duplicate suppression and stale-check behavior were tested locally. A subsequent live test verified the scheduled trigger, browser notification and post-repair board update.

## Follow-up live checks on 30 December

See [the test records and reproduction procedure](docs/live-checks/README.md). All experiments ran on the disposable lab. A separately approved test updated and restored Guest Offers on the private demo shop through the owner console. Schedule timestamps and browser observations are recorded separately from checkout duration.

| Experiment | Attempts | Mean restore (s) | Elapsed (s) | Finding |
| --- | ---: | ---: | ---: | --- |
| [Hidden random fee among six additions](docs/live-checks/blind.json) | 12 | 2.87 | 245.79 | Matched the sealed plugin identity |
| [Two independent fees](docs/live-checks/independent.json) | 8 | 2.95 | 163.34 | Neither individual reversion worked. Inconclusive |
| [Scheduled private store investigation](docs/live-checks/patrol.json) | 6 | 3.29 | 172.68 | Coupon failure twice and targeted reversion passed twice |
| [New approved browser repair](docs/live-checks/post-check.json) | 4 | 2.96 | 101.81 | Matching database, all three prior orders retained |
| [First WordPress admin export](docs/live-checks/import.json) | 2 | 3.81 | 76.40 | Two matching receipts qualified the new reference |
| [Changed WordPress admin export](docs/live-checks/change.json) | 6 | 3.19 | 213.79 | Earlier import selected, coupon failure reproduced and one reversion verified |

Both scenario reports matched the private agent on read-back from Box except for the final local save timestamp. The first export archived six artifacts and the changed export archived 18. The paired shop retained its own verified reference. The lab was reset and the temporary administrator count returned to zero.

The first two timed runs exclude fixture and backup preparation. Other rows include backup capture or scenario upload on the agent through the verdict and exclude final Box filing. The first two cases used generated faults and a real browser on WooCommerce. A forced SIGKILL after the atomic swap exercised recovery on a disposable installation. The child died before the next journal update, and the parent recovered using the saved phase and fingerprints. This exercise covers manual recovery after process failure.

## Architecture and competitive context

[WooCommerce's troubleshooting guide](https://woocommerce.com/document/how-to-test-for-conflicts/) recommends staging, backups and repeated reactivation. [CheckView](https://checkview.io/) already automates WooCommerce journeys with recordings. Whodunit combines a complaint, store history, a specific backup pair and repeated reversions on the latest data. This is a narrower diagnostic workflow. Other systems can implement equivalent isolation.

[Fly Sprites](https://docs.sprites.dev/working-with-sprites/) allow the agent to persist independently of a disposable environment. Restoring the lab removes orders, cart state and PHP processes between experiments. An operator could arrange this locally with comparable isolation. The separate store and agent keep business data, investigation history and evidence outside the restore boundary. [Fly connectors](https://docs.fly.io/sprites/sprites-2/connectors) keep upstream credentials away from model prompts and app files. Box stores independently retrievable software, data and observations across attempts. This setup requires a dedicated private Box account because connector access is broad.

[Hack-mas](https://fly.io/hackmas/) calls for a personal agent on Sprites using at least one connector. The agent, store-specific history, scheduled checks, Box and OpenRouter directly serve that goal. The official page also calls for public sharing and a code and demo submission by the January 1 deadline. No public post or submission was made. A private repository or authenticated board alone is insufficient for reviewers without access.

## Remaining limits

The agent has one fully paired store. Additional manual scenarios are separate from its health and repair history. Guest checkout, price and coupon complaints use one discovered cart, English block checkout and cash on delivery. Product discovery includes simple products and concrete variations. No real payment, arbitrary shipping selection, email-restricted coupon discovery, universal host onboarding, multisite, automatic rollback of a database or production deployment is claimed. The planner can suggest a permitted experiment. Only verified trial counts appear in the summary. Unsupported complaints can be rejected by conservative keyword rules. The owner question UI reads same-store evidence and is limited to a small set of topics. There is no independent repair login on the board, multi-user access model or externally delivered alert system. The lab cannot safely process actively hostile code. Next priorities are a separately owned merchant installation, more independent incidents and supervision for complete host failure. A single reproduced conflict gives no estimate of general accuracy.
