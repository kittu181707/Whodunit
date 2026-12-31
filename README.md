# Whodunit

**Your checkout broke last night. By breakfast, the case is solved.**

You run a small WooCommerce shop. Several plugins updated overnight and customers can't pay. Which update did it? Rolling the whole shop back would erase the orders that came in since.

Whodunit is a personal agent that finds out. It rebuilds your shop in a private lab, tries to buy something like a real customer, and undoes one change at a time until checkout works. When the evidence is strong enough, you can watch the failure and the working checkout side by side. If Whodunit cannot isolate the cause, it says so. Investigations never change your live store.

![A solved case: Mailchimp for WP and FAZ Cookie Manager broke guest checkout together](docs/board.png)

*A live case from 30 December, shown in the current board. Two published plugins each work alone and [block guest checkout together](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/). Whodunit found the pair in 8 checkouts and 242 seconds. [Evidence](docs/validation/published.json).*

## How it works

1. **You complain** in your own words, such as "SAVE10 is rejected at checkout". A nightly patrol also checks without being asked.
2. **It takes a fresh backup** and picks the newest earlier backup that passed checkout.
3. **It checks the simple answers first.** A missing coupon, an ambiguous product name or an out-of-stock item stops the test before checkout.
4. **It reproduces the failure twice** in a real browser. If it can't, it says so.
5. **It ranks the suspects.** A model weighs which WooCommerce hooks each change touched and what the PHP log says.
6. **It experiments.** Every trial starts from a clean copy with today's orders. Only the browser result decides who is guilty.

## Why Sprites and connectors

| | |
| --- | --- |
| **A lab it can wreck** | Each trial restores a checkpoint in about 3 seconds, then installs a different set of plugins. |
| **A sealed room** | The lab holds no keys and has no outside network, so a cloned shop can't email customers or charge cards. |
| **Three private Sprites** | The agent, the lab and the demo store. The agent can only restore and run the lab. |
| **Box connector** | Backups, recordings, reports and past convictions. The agent reads its own case history from Box. |
| **OpenRouter connector** | Reads the complaint and ranks suspects. Keys stay in Fly's gateway. No plugin code, logs or customer data are sent. |

## Try it

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -b
node --test tests/board.test.js
WHODUNIT_REVIEW=/path/to/cases python -m uvicorn server:app   # read-only board
```

To run investigations you need three Sprites and a Box account. Follow the [setup guide](docs/setup.md).

## What it can and can't do

- **Handles** checkout and coupon failures caused by a plugin update, a new plugin, a silent file change, or two plugins that clash.
- **Says so and stops** when the cause is something else, results are flaky, or WordPress, PHP or the theme changed too.
- **Doesn't cover** real payment gateways, other kinds of websites, or problems outside buying.
- **Is a demo**, tested on a private shop with fictional customers and cash on delivery. A repair needs the owner's explicit approval.

More: [setup and behavior](docs/setup.md) · [operator guide](docs/operator.md) · [measurements and limits](ENGINEERING.md) · [live test records](docs/live-checks/README.md)

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/).
