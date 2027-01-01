# Whodunit

**Whodunit is a personal AI agent for WooCommerce store owners.** It finds plugin changes that break carts, discounts or checkout, shows you what went wrong, and restores a working version with your approval.

[Open Whodunit](https://whodunit-agent-caqza.sprites.app/) · [Connect a store](#connect-a-store) · [Run locally](#run-locally) · [Deploy on Fly.io](docs/setup.md#provision-the-demo-once)

![Whodunit identifies Guest Offers 1.1.0 and shows six checkout attempts before the update, with the update and after reverting it.](docs/images/guest-offers.png)

## The store looks fine. The coupon fails.

Three plugins updated overnight. This morning, a shopper says their coupon stopped working. Which update do you undo? Disabling plugins while customers are shopping can break something else. Restoring yesterday’s backup could erase today’s orders.

[WooCommerce powers over 4 million stores](https://woocommerce.com/press/). In [Baymard’s survey of US online shoppers](https://baymard.com/lists/cart-abandonment-rate), **17%** cited website errors or crashes as a reason for abandoning a cart, excluding people who were just browsing. The survey covers ecommerce broadly and does not measure plugin failures specifically.

## How Whodunit finds the cause

1. **Keep a working copy.** When you connect a store, Whodunit tests a purchase in a private lab. A successful check gives it a reference for the next update.
2. **Test a purchase.** Report what happened in your own words, or let the WordPress plugin flag a change. A browser checks the cart, discount, total and order confirmation.
3. **Isolate the change.** The agent compares the latest copy with the most recent one that passed. It tests different plugin versions against the same cart. The model prioritizes suspects. The browser decides whether the purchase worked.
4. **Review the fix.** Watch the recordings. For an eligible update, approve the exact version in WordPress. The plugin verifies the files, replaces that plugin alone and sends a fresh copy for another check. Your order database stays in place.

If the lab cannot reproduce a failure consistently or isolate a cause, Whodunit reports what it could verify and withholds the repair.

## One case at Paper Trail Supply

An **$18** calendar cost **$16.20** with a 10% coupon. After we updated Guest Offers from 1.0.0 to 1.1.0 on our WooCommerce test store, the same guest saw “Coupon is not valid.” In [case A872](docs/engineering.md#a-connected-woocommerce-store), both attempts with the update failed. Both attempts with the earlier version restored the discount.

We approved the repair in WordPress. The follow-up check passed, and we placed a second order through the storefront. WooCommerce still listed both orders at $16.20.

| Report a problem | Verify the repair |
| --- | --- |
| [![Whodunit home page with the complaint box and Check now action](docs/images/home.png)](docs/images/home.png) | [![Paper Trail Supply receipt after the repair showing the $1.80 discount and $16.20 total](docs/images/verified-order.png)](docs/images/verified-order.png) |

Whodunit also reproduced a [reported conflict between Mailchimp for WordPress and FAZ Cookie Manager](https://wordpress.org/support/topic/v1-27-0-issue-with-woocommerce-checkout/). Each worked alone. Together they blocked guest checkout. [See the eight recorded trials](docs/evidence/published.json).

## Why Fly.io Sprites and the Box connector

Every test order changes the test database. If the next experiment inherits that order, a coupon limit or stock change could make an innocent plugin look responsible.

- **The agent Sprite** keeps the case open after you close the browser. It coordinates the experiments and serves the case board.
- **The lab Sprite** restores a clean [Fly.io checkpoint](https://docs.fly.io/sprites/sprites-2/overview) before each attempt. It runs WordPress, WooCommerce and a real browser with outbound internet access blocked. It has no connector credentials.
- **The Box connector** keeps store copies, recordings and reports outside the lab. The agent can retrieve the last passing copy and keep the evidence through every reset. [Fly’s connector gateway](https://docs.fly.io/sprites/sprites-2/connectors) handles authentication, so the app never needs the Box access token.
- **The OpenRouter connector** lets the agent interpret the complaint and rank plugin changes. It cannot approve a repair.

## Connect a store

Start with a staging store you control. Connect it **before** an update so Whodunit can save a working version.

1. Open **Connect store** and choose **Connect my WooCommerce store**.
2. Download the paired ZIP. Keep it private. In WordPress, go to **Plugins → Add Plugin → Upload Plugin**, install it and activate it.
3. Under **Tools → Whodunit**, review what leaves the store and authorize the first copy. Wait for a passing check. Leave WP-Cron enabled for automatic checks.

The plugin sends active plugin and theme files, store metadata, a small catalog and general discount rules. Customers, orders, passwords, original coupon codes and plugin settings stay on your site. A fault that depends on private settings may be missed.

**Coverage today** includes guest purchases with one item, an optional coupon and cash on delivery. Whodunit can investigate a new plugin, an update or a conflict. It can restore a verified earlier version of an eligible plugin. It does not test live card payments or repair themes, WordPress core or PHP. [See the limits and measurements](docs/engineering.md).

## Run locally

Use Python 3.12 on Linux or WSL and a current Node.js release. The read-only board needs no Fly or Box credentials.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -b
node --test tests/board.test.js
WHODUNIT_REVIEW="$(mktemp -d)" python -m uvicorn agent.server:app --host 127.0.0.1
```

Open [localhost:8000](http://127.0.0.1:8000/). An empty review directory shows the starting screen. For an investigation, follow the [deployment guide](docs/setup.md).

## Repository map

| Directory | Contents |
| --- | --- |
| [agent/](agent/) | Web app, case history, experiment selection and connector clients |
| [wordpress/](wordpress/) | Store connection, export and owner-approved plugin restoration |
| [lab/](lab/) | Isolated WordPress environment and browser verifier |
| [store/](store/) | Private test store backups and repair tools |
| [demo/](demo/) | Paper Trail Supply storefront and controlled plugin update |
| [ops/](ops/) | Deployment, owner console and offline replay tools |
| [tests/](tests/) | Python and browser tests, with live checks kept separate |
| [docs/](docs/) | [Setup](docs/setup.md), [operations](docs/operator.md) and [case evidence](docs/evidence/) |
