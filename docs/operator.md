# Operator guide

## A paired shop

Only use the private demo with a trusted, single-user workstation. The agent's backup permission cannot run maintenance commands. For a repair, stop other writers, review the plugin and backup evidence, confirm that downgrade is supported and ensure an operator can recover the original code. A database hash detects changes after they occur. It cannot prevent them.

### Windows owner app

Use the dedicated Windows owner account and its existing authenticated Whodunit Fly profile. To provision once, install the repository dependencies in a Python environment, then run the following in PowerShell from the project directory. Use the actual paths on that workstation.

```powershell
.\ops\install-owner.ps1 -Pythonw .\.venv\Scripts\pythonw.exe -Fly C:\tools\flyctl.exe
```

The installer creates a shortcut. It does not create a login, token, startup service or billing rule. The app expects the authorized profile under `%LOCALAPPDATA%\Whodunit\fly` and limits owner operations to the configured private demo organization. Never share that profile. No other organization or store is supported by these controls.

1. Double-click **Whodunit Owner**. Select the proposed repair or an existing journal. The app retrieves the case and plugin automatically. If the app is already running, open [Store care](http://127.0.0.1:8976/) on this workstation.
2. Confirm the shop is idle, maintenance mode is on, other writers are paused and the package downgrade is compatible. Read the proposed version change, check results and plan fingerprint. Reject it or tick the confirmation and approve only the displayed proposal. A second confirmation names the case and change. If the proposal expires, investigate again.
3. Wait for the fresh checkout and the store journal. A restored directory alone says nothing about checkout health. If the app was interrupted, reopen it to reconcile its durable decision with the store journal. Only a matching, already approved unfinished exchange may be automatically restored. A paused job, verification error, host failure or conflicting state requires review. Do not approve the same operation again.
4. **Enable** under **Desktop alerts** opts in to a private check every five minutes. Closing the browser keeps this process running. **Quit owner app** stops checks. No monitoring occurs during sleep or after exit until the app runs again. Each event is reserved before notification and stored in `%LOCALAPPDATA%\Whodunit\owner.sqlite`. Confirmed means Windows signaled display. Attempted means display was unconfirmed. Unsuccessful indicates a local delivery error. Browser alerts have separate permissions and history. Use one channel to avoid two displays. Desktop checks can consume Fly credits.

### Fallback console

Start the console from the repository with the operator's existing Fly access. Specify `--fly /path/to/flyctl` if needed.

```sh
python -m ops.console --org "$ORG"
```

1. Open **Review in owner console** on an eligible case, or enter its case ID and plugin directory at [127.0.0.1:8976](http://127.0.0.1:8976/). Check the displayed organization and shop. Use **Read store journal** for an existing repair.
2. **Prepare proposal** stages files outside the web root. Check the case, versions, trials, expiry and fingerprint against the intended change. Reject an unwanted proposal. A fresh investigation is required after expiry.
3. Only with specific owner authorization, tick the maintenance and compatibility confirmation and select **Approve and verify**. Review the browser confirmation. Wait for the post-check and database comparison. Keep the process running until a final receipt appears.
4. If disconnected, read the journal before retrying. Use recovery only for the exact interrupted exchange. A changed database or runtime requires manual review. If the old files are restored, consult the separate fresh checkout result before reopening. The previous problem may still exist. Close the console with Ctrl+C when finished.

The console uses loopback, browser origin checks and the existing Fly operator account. Any trusted local process with the same access can act as operator. Never expose the console to a shared machine, reverse proxy, public network or the model. Only the private demo supports file replacement. See [CLI and limitations](../ENGINEERING.md#repair-boundary).

## Follow a case

Ask about the cart, tests, changed plugins, previous incidents, orders or a repair. The agent saves the last 24 question and answer pairs per case on its private disk. Case evidence is also archived in Box. Discussion text stays out of the Box report. An ambiguous question can go to the configured model to choose a topic. Do not enter personal information, credentials or secrets. Topic selection cannot start an experiment or approve a proposal.

The board shows the latest paired check and most recent qualifying pass. It flags a pass older than 24 hours when still the latest result. **Enable browser alerts** requires browser permission and an open board. Background tab throttling, suspended Sprites and unavailable networks can delay updates. Polling may consume compute. The system sends no external messages. A repeated nightly failure with unchanged inputs, control and failure step still runs two control and two latest checkouts, then links the incident and skips a duplicate search.

## Another authorized WooCommerce installation

A website URL alone permits only the public page check. A manual export can reproduce a limited scenario. This requires a trusted administrator, reviewed packages and a private environment. All people with board access can see its cases. Use an independent deployment for unrelated owners.

1. On an authorized staging site, download the exporter from the private board and install the ZIP through WordPress. Go to **Tools → Whodunit**, review the disclosed data, tick the authorization checkbox and download the JSON. The action checks both `manage_options` and `manage_woocommerce`, a POST and [WordPress request intent](https://developer.wordpress.org/reference/functions/check_admin_referer/).
2. Preview the file locally in the board's connection dialog before sharing. The preview reads the selected file in the browser. It includes the HTTPS home URL, site name, currency, software inventory, up to 20 visible in-stock virtual simple products and 10 general coupon rules. The exporter omits order and user tables, credentials, plugin settings, actual coupon codes and SQL. Treat catalog, origin and discount details as private. The replay creates new coupon codes.
3. Supply authorized, independently reviewed archives matching the export under `plugins/<slug>.<version>.zip` and `themes/<slug>.<version>.zip`. Each ZIP must contain its named directory. The import never fetches code from a site-provided URL. The operator is responsible for package provenance and confirming ownership. The JSON is unsigned. Format 2 compares installed file paths and bytes with each reviewed archive. A mismatch stops import. Legacy format 1 does not have this proof and still needs manual provenance review.
4. Within an hour run the local preflight. Replace the example paths and origin with your own.

```sh
python -m ops.import_store --org "$ORG" --origin https://shop.example \
  --export /private/whodunit-scenario.json --packages /private/reviewed \
  --complaint "Guest checkout fails"
```

5. Append `--run` only for an approved transfer to Fly and Box. This requires Fly file-copy and exec access on the agent. The operator stages a private archive, verifies its SHA-256 before extraction and removes the temporary files afterward. If the connection fails check the board before retrying. Each origin has a separate Box folder under Whodunit/Scenarios. The first unmodified checkout needs two matching passes. Export again after a change and supply the new packages. Open the returned case ID on the board.

The host must be a root HTTPS site, with one standalone theme and versioned directory plugins. WordPress and PHP must match the checkpoint. The agent uses the catalog on the lab database with its checkout settings. This cannot reproduce every merchant configuration, activation hook, tax, extension state, shipping rule or payment service. The export cannot establish production health or authorize a repair. A paired store with a verified backup service is needed for full snapshots. A private staging WordPress installation supplied the tested admin exports. An independent merchant installation remains unverified.

## Reproduce the engineering checks

The offline assessment consumes the archived observations once each. It makes no network requests.

```sh
python -m ops.assess_replay docs/extension-replay/report.json
```

For optional live checks reserve the disposable lab exclusively, outside all agent runs and patrols. Each command replaces its disk from checkpoint v1 and consumes Fly compute. These test tools run independently of the agent lock. Never target a store. Review the [MC4WP](https://downloads.wordpress.org/plugin/mailchimp-for-wp.4.14.0.zip) and [FAZ](https://downloads.wordpress.org/plugin/faz-cookie-manager.1.27.0.zip) archives and save both under their original filenames. The replay verifies the pinned hashes. Use a new output directory.

```sh
python tests/replay_extensions.py --org "$ORG" --packages /private/extensions --out /private/new-run --exclusive-disposable-lab
python -m ops.assess_replay /private/new-run/report.json
python -m ops.lab_check export --org "$ORG" --exclusive-disposable-lab
python -m ops.lab_check recovery --org "$ORG" --exclusive-disposable-lab
python -m ops.lab_check crash --org "$ORG" --exclusive-disposable-lab
```

If the controls fail or the joint installation works, retain that result. A shortened run lacks the eight observations required by the archived interaction check. On interruption, confirm that v1 is restored before returning the lab to the agent.


### Live selector versus recorded replay

Use the authorized private agent with no concurrent lab users and a currently passing Box reference. Put the reviewed scripts `tests/live_published.py`, `tests/replay_extensions.py` and `tests/live_blind.py` in a private test directory outside the app. Put the two pinned archives into its `packages/` subdirectory. Run the following from the deployed app with that directory substituted. This uses the real planner and browser, resets the disposable lab and consumes resources. The first command archives observations under a separate Published namespace in Box. The second uses generated plugins, keeps data locally and seals a randomly selected change before diagnosis. Neither command creates merchant repair eligibility.

```sh
PYTHONPATH=. ../.venv/bin/python /private/tests/live_published.py
PYTHONPATH=. ../.venv/bin/python /private/tests/live_blind.py content
```

### Optional WordPress administrator exercise

This requires explicit permission to create a temporary lab administrator, sign in, install the exporter, change a generated test plugin and restore the disposable v1 checkpoint. Ensure no user or automation is running a case and reserve the lab for this entire exercise. The initial lock check is a preflight only. The exporter ZIP must match the reviewed source. Use a clean scenario namespace for the first reference and supply the exact authenticated lab URL. Only the site home metadata uses that origin. The test browser connects to WordPress over loopback.

```sh
python -m ops.admin_check --org "$ORG" --origin "$LAB_URL" --exporter /private/whodunit.zip --out /private/new-export --approved-disposable-login-and-reset
```

Review the exported catalog, offers and software archives. Use the import command above with `--packages /private/new-export` and the same lab origin. Run the initial.json import first, verify both receipts and confirm archival before running changed.json. Inspect both reports in Case files. The first site's directory and credentials are erased by restore. If the operator process is interrupted, inspect and restore the disposable checkpoint before further work. This test keeps the demo store separate from the lab scenario. Repeating with a new random plugin under a previously tested origin may trigger the removed-plugin guard.
