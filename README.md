# Whodunit

A small store can lose orders for hours before anyone notices a broken checkout.
Whodunit aims to replay checkout on an isolated copy of a WooCommerce store,
test which plugin changes triggered the failure, and give the owner evidence
without touching the live store.

## Phase 0 · Fly and Box risk checks

This checkout contains the first two probes. The first checks the Sprite and
its connector access. The second writes one 30 MB test file to Box and checks
the downloaded bytes. Neither runs an agent or creates a store or lab.

### 1. Check the agent Sprite

Use Python 3.10+ and [flyctl](https://docs.fly.io/flyctl/install) v0.5.34+
with your local Fly login. Review the [Free plan](https://docs.fly.io/about/free-plan)
before creating any resources. Exhausting the monthly allowance can move the
organization to Developer and trigger charges for the full month.

From this directory, substitute your organization slug for `ORG`. If your
current flyctl is older, pass `--fly PATH_TO_FLYCTL` to the script.

```sh
python phase0/agent.py --org ORG --create
```

The runner counts all Sprites, including sleeping ones. It reuses
`whodunit-agent` when present and refuses to create a fourth Sprite. Omit
`--create` on later checks. The runner streams only the probe source over stdin
using [fly sprites exec](https://docs.fly.io/sprites/quickstart).

The probe asks the internal gateway for its connector list, then checks the
legacy URL. A 404 from the second URL is expected on Sprites 2. If only the
legacy gateway works, stop and review the [organization settings](https://docs.fly.io/sprites/sprites-2/overview).
The probe accepts a single connected Box account and uses its returned
`gateway_base_url`. It prints provider names without credentials or signed links.

### 2. Authorize Box and test the transfer

In the [Fly dashboard](https://fly.io/dashboard), open the organization,
then **Sprites → Connectors → Add connector → Box**. Use a dedicated demo
account if possible. The [Box connector](https://fly.io/sprites/ecosystem/)
has account-wide read and write access, even when you specify a folder ID.
After OAuth, disable **Allow all sprites**, set the name prefix to
`whodunit-agent`, check the authorized list, and save. Keep the lab excluded.
No Box API key belongs on the Sprite.

```sh
python phase0/agent.py --org ORG
python phase0/agent.py --org ORG --box-folder FOLDER_ID
```

Use a numeric folder ID for the demo. The second command checks the
[gateway examples and provider notes](https://docs.fly.io/sprites/sprites-2/connectors) for
the Box upload route before transmitting anything. Box uses a separate
[upload host](https://developer.box.com/reference/post-files-content).
The probe sends the file through the gateway with metadata first and a known
content length. It reports [download redirects](https://developer.box.com/reference/get-files-id-content),
follows HTTPS redirects only to `dl.boxcloud.com`, and compares both size and
SHA-256. A direct 200 means the client saw no redirect. It cannot establish
what happened upstream.

Each successful upload leaves a uniquely named `whodunit-probe-*.bin` in Box.
The connector does not support deletion. Remove the file in Box when finished.
Stop on any transfer failure before creating the lab.

### Lab control options · decision pending

1. Check the live catalog for a Sprites admin connector and verify that it
   supports lab-only restore and exec. Fly's listed Machines connector targets
   the Machines API. Its presence alone cannot confirm Sprites access.
2. Evaluate [service grants](https://docs.fly.io/sprites/sprites-2/internal-network)
   for `sprite.restore` and `sprite.exec` from the agent to the lab. Grants
   survive a checkpoint restore. Test both operations with egress blocked
   before relying on them.
3. If neither route works, discuss a [scoped token](https://docs.fly.io/sprites/sprites-2/scoped-tokens)
   with the owner before creating or placing a credential anywhere.

### Offline verification

```sh
python -m unittest discover -s tests -vb
```

These tests use fixtures and a local HTTP server. Only a live run from
`whodunit-agent` can validate the gateway, Box access, and redirect behavior.
