# What Whodunit has verified

[Overview](../README.md) · [Setup](setup.md) · [Operator guide](operator.md)

## A connected WooCommerce store

On January 1, 2027, we connected Paper Trail Supply, a local WordPress 7.2 and WooCommerce 11.4.1 test store, to the agent on Fly.io. We installed the paired WordPress plugin, authorized an export, and placed an order for an $18 calendar using a 10% coupon. We then installed Guest Offers 1.1.0 in place of 1.0.0. A guest could still buy the calendar at full price, but the store rejected the valid coupon.

| Case | What the browser observed | Elapsed |
| --- | --- | ---: |
| D628 | The first copy produced two $16.20 receipts. | 87 s |
| [A872](images/guest-offers.png) | Two passes with the earlier files, two failures applying the coupon after the update, two passes when the lab undid that update. | 233 s |
| [E92F](images/verified-order.png) | Both orders on the fresh copy totaled $16.20 after the owner approved the repair. | 91 s |

Before approval we verified a full backup of the test site. After approval we compared the restored plugin file with the original 1.0.0 file. They matched byte for byte. On the storefront, the next order received the discount. WooCommerce listed the earlier order #18 and new order #20 at $16.20 each. All customers were fictional and all orders used cash on delivery.

Guest Offers is a [controlled test plugin](../demo/guest-offers/). The next case uses published third-party packages.

## Investigations on the private Fly store

These December 30 records cover a separate store running on a third Sprite. Each link opens the observations for that case. Time includes the investigation and, for scheduled and post-repair checks, taking a new backup.

| Case | Attempts | Elapsed | Result |
| --- | ---: | ---: | --- |
| [Published plugin conflict](evidence/published.json) | 8 | 242 s | Both plugins identified |
| [Hidden fault among six plugins](evidence/blind.json) | 12 | 246 s | Correct plugin identified |
| [Two independent faults](evidence/independent.json) | 8 | 163 s | Inconclusive |
| [Scheduled check](evidence/patrol.json) | 6 | 173 s | Faulty update identified |
| [Check after approval](evidence/post-check.json) | 4 | 102 s | Checkout passed and the database hash was unchanged |

**Published conflict.** We chose the packages and settings from a [WordPress support report](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/). The investigator chose the experiments. FAZ Cookie Manager 1.27.0 and Mailchimp for WordPress 4.14.0 each worked alone, and guest checkout failed with both active. Either removal restored checkout twice. That establishes the interaction in this environment. It leaves open which plugin should change. The [fixed replay](evidence/replay.json) and [failure screenshot](evidence/replay.png) document a separate reproduction.

**Hidden fault.** The test generated six plugins, picked the faulty one at random and recorded a salted hash of the answer before the first checkout. The [evidence test](../tests/test_evidence.py) checks the hash and compares the answer with the finding.

**Interrupted repair.** On a disposable shop we killed the process before the file exchange, immediately afterwards, during verification and during recovery. Each test restored the original files and preserved the orders. We have not tested losing the host.

## How much can the search resolve?

The [benchmark](../ops/compare_search.py) sends 430 simulated fault patterns through the search code without a browser or model. These numbers measure search behavior under a fixed budget. They cannot predict accuracy on merchant stores.

| Pattern | Cases | [12 attempts](evidence/benchmark-12.json) | [36 attempts](evidence/benchmark-36.json) |
| --- | ---: | --- | --- |
| One bad plugin among 2 to 16 | 48 | 48 exact | 48 exact |
| One bad plugin among 64 | 64 | 64 inconclusive | 64 exact |
| Two plugins that clash among 3 to 16 | 151 | 3 exact, 148 partial | 151 exact |
| Two independent faults among 3 to 16 | 151 | 151 inconclusive | 151 inconclusive |
| Unstable results or too few attempts | 16 | 16 inconclusive | 16 inconclusive |

A partial result isolates one change that restored the purchase while leaving the other plugin unidentified. Neither budget produced a false attribution in this simulation. The default is 12 attempts.

To replay the observed trials and repeat the simulations locally, run these commands from the repository root after [installing the dependencies](../README.md#run-locally).

```sh
python -m ops.assess_replay docs/evidence/replay.json
python -m ops.compare_search --budget 12
python -m ops.compare_search --budget 36
```

[Live tests](operator.md#live-checks) require a separate disposable lab. Never introduce the test fault on a merchant store.

## Limits

- **Coverage.** Each investigation follows one fictional guest through English WooCommerce checkout, with one item, at most one coupon and cash on delivery. It checks amounts and the receipt. It cannot verify real payment gateways, logged-in customers or subscription renewals.
- **Store fidelity.** Connected stores can use classic or block checkout and child themes. The lab rebuilds a sample catalog and general discounts. It treats an exported variation as a simple item at the same price. It cannot test the variation selector or reproduce every plugin setting, shipping rule or integration.
- **Evidence.** A failure must occur twice at the same step. A proposed remedy must pass twice. Intermittent faults may still escape detection. An investigation can end without a diagnosis.
- **Repairs.** WordPress can reinstall an eligible earlier plugin version. File replacement cannot undo database migrations. The owner needs a full backup and must check compatibility. WordPress core, PHP and theme repairs are outside the supported workflow.
- **Deployment.** The tests used controlled stores. Independent merchant traffic, real payments and actively hostile plugin code remain untested. Keep trusted credentials and the operator console away from the lab.
