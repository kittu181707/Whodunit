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

The console uses loopback, browser origin checks and the existing Fly operator account. Any trusted local process with the same access can act as operator. Never expose the console to a shared machine, reverse proxy, public network or the model. Only the private demo supports file replacement. See [the command line](#command-line).

### Command line

The same actions work without the console. Use the case ID, plugin slug and full digest printed for the proposal.

```sh
python ops/owner.py --org "$ORG" prepare "$CASE" "$SLUG"
python ops/owner.py --org "$ORG" status "$CASE"
python ops/owner.py --org "$ORG" approve "$CASE" "$DIGEST"   # only with owner approval
python ops/owner.py --org "$ORG" reject "$CASE" "$DIGEST"
python ops/owner.py --org "$ORG" recover "$CASE" "$DIGEST"   # only an unfinished exchange
```

A proposal expires after 30 minutes. It is refused if the evidence, files or database changed since it was prepared, if the change adds or removes a plugin, or if the update changed the database or might have. After the exchange a fresh lab check must pass. Recovery puts the original files back, so the original problem may return. No step imports an old database.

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

## Live checks

These use the real planner and browser on the private agent. They reset the disposable lab from checkpoint v1 and use Fly compute. Make sure no case or patrol is running, and never point them at a store.

Copy `tests/live/` to a private directory on the agent, outside the app. For the published conflict, put [Mailchimp for WordPress 4.14.0](https://downloads.wordpress.org/plugin/mailchimp-for-wp.4.14.0.zip) and [FAZ Cookie Manager 1.27.0](https://downloads.wordpress.org/plugin/faz-cookie-manager.1.27.0.zip) in its `packages/` folder under their original names. The script checks their hashes. Run from the deployed app directory.

```sh
# A real conflict between two published plugins
PYTHONPATH=. ../.venv/bin/python /private/live/live_published.py
# A random hidden fault. Use "independent" for two separate faults
PYTHONPATH=. ../.venv/bin/python /private/live/live_blind.py blind
```

From a workstation, repeat the fixed set of eight trials and feed them to the investigator offline:

```sh
python tests/live/replay_extensions.py --org "$ORG" --packages /private/extensions --out /private/new-run --exclusive-disposable-lab
python -m ops.assess_replay /private/new-run/report.json
```

If a run is interrupted, restore v1 before returning the lab to the agent.
