# Live WooCommerce checks, 30 December 2026

Only the private test shop and disposable Fly lab were used. All orders were cash-on-delivery test orders in the lab. No payment service was called. Results are individual observations, with no extrapolation to production accuracy.

## Randomized faults

The [test harness](../../tests/live_blind.py) read the latest paired snapshot from Box. It generated new plugin names and fee amounts, selected the fault with the operating system random source and recorded a salted SHA-256 commitment before any browser trial. Neither the planner nor the search routine received the answer. The harness revealed the answer after the verdict, compared the commitment and checked the individual trials. No generated snapshot was promoted to a verified backup.

- [Blind six-plugin test](blind.json) took 245.79 seconds for 12 trials, including the planner. Two controls passed, then the cart rose from $18 to $35 twice. Testing a group of three and then two narrowed the candidates. Removing the first candidate left the fault. Removing the second restored both $16.20 receipts. The verdict matched the hidden plugin. This test covers both the blind search and the more-than-four case. The tester designed the fee fault, while the specific plugin identity and amount were randomly generated.
- [Independent failures](independent.json) took 163.34 seconds for eight trials. The first control observed $18 before coupon. The combination produced $28 twice. Removing each change separately produced $19 twice or $27 twice. No individual fix passed. Whodunit returned inconclusive with no implicated plugin. This demonstrates safe abstention when independent defects overlap. It cannot certify a combined repair.

These timings exclude retrieval and stimulus preparation. Each browser check started with a native checkpoint restore. The synthetic harness kept recordings on the agent. The JSON files show zero Box artifacts for these two generated cases. For a reviewed reproduction, copy the test harness to the private agent, change into its app directory and run it under the existing virtual environment with the project on PYTHONPATH.

```sh
PYTHONPATH=. ../.venv/bin/python -u ../live_blind.py blind independent
```

Requires the single writer lock, a working paired Box backup and an exclusively disposable v1 lab. Blind outcomes and durations vary. To validate the published commitments and trial rows offline, run `python -m unittest discover -s tests -p test_observations.py`. The [projection utility](../../ops/observations.py) checks repeat results, totals and evidence inventory and omits customer, coupon and account details. Keep the source reports private.

## Forced process termination

The [Linux recovery drill](../../tests/live_recovery.py) created a temporary plugin and established a real WooCommerce order. The child process received SIGKILL immediately after the atomic directory exchange and before writing the next journal phase. The parent checked the signal exit code, reread the persisted switching phase and verified the replacement fingerprint. The replacement broke the coupon. Journal recovery restored the original fingerprint. Two fresh receipts matched the control and the original order ID was retained. The lab was reset to v1 afterward. This tests abrupt process loss and explicit recovery. It does not demonstrate automatic host recovery after power loss.

```sh
python -m ops.lab_check crash --org "$ORG" --exclusive-disposable-lab
```

## Issues found

1. Cold Box reads initially failed with HTTP 500 and `oauth_unreachable`. A later probe returned 200 without a login. [Fly's support discussion](https://community.fly.io/t/box-connector-calls-fail-for-about-a-minute-after-its-sign-in-expires-oauth-unreachable/29466) describes a similar renewal delay. The gateway now retries this specific Box read failure for longer and never resends an upload. The retry path has automated coverage. A second token expiry was not forced.
2. An OpenRouter draft counted all 12 attempts as failures. The observed split was eight passes and four failures. Trial summaries now use the verifier counts, and the board hides old free-text drafts.
3. A pending archive could surface as an incident before completion. A notification could also be marked delivered as soon as its constructor returned. The board now waits for the browser's show event. A temporary relay connection reset during test preparation also exposed a need for read retries in the observer.
4. The command-line site check in the test setup refreshed two theme caches. The WordPress options auto-increment counter moved by two. The remaining SQL matched the initial backup, including all six order-related tables compared directly. The setup guard now reads the homepage with a SELECT. This comparison was diagnostic only. The store's actual repair guard still compares the complete database, including caches.

## Scheduled detection and approved browser repair

The store operator paused HTTP traffic on the private shop and introduced only the authorized Guest Offers update. Fly recorded both the scheduled and actual trigger at 12:59:00 UTC. The temporary schedule used the same nightly command as the existing patrol. Its run exited 0 at 13:02:21 UTC. The temporary automation was then deleted and the original nightly schedule remained enabled.

The [patrol observations](patrol.json) show six checkouts. The latest database passed twice with the earlier plugin, failed twice while applying a coupon with the update, then passed twice after undoing just that update. The agent retrieved 18 of 18 artifacts from Box after upload. Chrome delivered the notification to a dedicated test profile through a private relay. The [observer](../../tests/live_patrol.py) required the browser show event, the same case ID and failure state, a working link to the patrol and zero page errors. This establishes browser delivery with an open board and granted permission. It does not confirm that a person read the notification.

With prior owner approval for that exact exchange, the browser followed the board link to the operator's local console. The operator verified the versions, trials, step and plan fingerprint, confirmed maintenance and approved the browser dialog. The live store exchanged the Guest Offers 1.1.0 directory for 1.0.0. The [post-check](post-check.json) shows four matches and 12 of 12 archived artifacts. The store independently read both reports from Box, verified the replacement fingerprint and matched the entire database against the post-update, pre-repair hash. The new reference was 20261230T130313Z-3641. The reopened storefront returned HTTP 200 with three completed orders still present.

To observe an authorized repeat, start a loopback Fly proxy on the agent's port 8080. Run the command below against its local port before the scheduled check. Use a clean output directory. The observer launches a temporary Chrome profile. Stop the proxy after the test. Follow the [owner procedure](../operator.md) for any subsequent operation. The observer cannot approve changes.

```sh
python tests/live_patrol.py --port 18987 --out /private/patrol-run
```

## WordPress administrator onboarding

On the private disposable lab, the [admin exercise](../../ops/admin_check.py) created a temporary administrator, signed in through the standard login screen and installed the reviewed exporter ZIP in WordPress. The browser downloaded two exports through Tools → Whodunit. A generated virtual item cost $57 and the generated rule discounted it by 6%. Both exports omitted the original coupon string and administrator details. The operator supplied archives from the lab's installed WooCommerce 11.4.1, the active standalone theme and the generated plugin. The environment was reset before replay. For the full procedure see the [operator guide](../operator.md#optional-wordpress-administrator-exercise).

The [initial export](import.json) passed twice at $53.58. This correctly yielded “could not reproduce” for the complaint. The [changed export](change.json) selected the initial check as its reference. Both control orders passed, both latest attempts failed at coupon application and both single reversions passed. The changed plugin was generated, and the operator already knew how that particular update failed. This is separate from the blind six-plugin test. The scenario used the lab's private HTTPS origin with WordPress admin on loopback. No independently operated merchant, live payment or arbitrary URL was tested.

After the test the agent read back both scenario reports from the per-origin Box workspace. They matched the agent reports apart from the last local save timestamp. The initial and changed cases archived 6 and 18 evidence files respectively. The paired shop still selected its own post-repair backup. The operator verified the scenario controls at 1440px and 390px, restored v1 and confirmed zero temporary administrators and absence of both test plugin directories.

The second upload initially stalled during streaming. The operator canceled the incomplete copy before it reached Box and cleaned up the partial file. The revised importer staged a 24,996,178-byte archive with Fly file copy and verified SHA-256 on the agent before extraction. It does not automatically replay a transfer or investigation on failure.

## Resource scope

At the 13:10:22 UTC sample Fly reported cumulative monthly estimates of 10¢ for the agent, 19¢ for the lab and 5¢ for the store. Those counters include unrelated earlier work, lag actual execution and do not price an individual test. Only the approved agent limit changed, from 10¢ to 25¢. The lab and store limits remained 40¢ and 15¢.
