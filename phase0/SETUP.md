# Whodunit

A small store can lose orders for hours before anyone notices a broken checkout.
Whodunit aims to replay checkout on an isolated copy of a WooCommerce store,
test which plugin changes triggered the failure, and give the owner evidence
without touching the live store.

## Phase 0 · Fly and Box risk checks

The Phase 0 scripts test connector access, a 30 MB Box transfer, a private
WooCommerce checkout, checkpoint recovery, and isolation. These are scripted
infrastructure checks. There is no LLM, order submission or live store in this phase.

### 1. Check the agent Sprite

Use Python 3.10+ and [flyctl](https://docs.fly.io/flyctl/install) v0.5.34+
with your local Fly login. Review the [Free plan](https://docs.fly.io/about/free-plan)
before creating any resources. Exhausting the monthly allowance can move the
organization to Developer and trigger charges for the full month.

From the repository root, substitute your organization slug for `ORG`. If your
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

### 3. Build a disposable checkout lab

The commands below use Bash with flyctl v0.5.43, an authenticated local
profile and an explicit organization. Run them from the repository root. Inspect
the full inventory first. Stop if there are already three Sprites or if the
lab name is in use. These install steps assume a fresh default Ubuntu Sprites
2 image with systemd and zero authorized connectors.

```bash
ORG=your-org-slug
LAB=whodunit-lab
AGENT=whodunit-agent
flyctl sprites list -o "$ORG" --json
```

The example limits for this project are monthly estimates before credits.
They do not cap organization spending.

```bash
flyctl sprites create -o "$ORG" "$LAB" --skip-console --no-start --label whodunit-lab
flyctl sprites spend-limit set -o "$ORG" "$LAB" 0.40
flyctl sprites spend-limit set -o "$ORG" "$AGENT" 0.10
lab_exec() { flyctl sprites exec -o "$ORG" -s "$LAB" --no-port-forward -- "$@"; }
agent_exec() { flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward -- "$@"; }
tar -C phase0/lab -cf - . | flyctl sprites exec -o "$ORG" -s "$LAB" --stdin --no-port-forward -- sh -c 'mkdir -p ~/whodunit && tar -C ~/whodunit -xf -'
lab_exec bash /home/sprite/whodunit/install.sh
lab_exec bash /home/sprite/whodunit/site.sh
lab_exec /home/sprite/whodunit/.venv/bin/python /home/sprite/whodunit/checkout.py
```

MariaDB uses Unix socket authentication. The PHP development server listens
only on loopback. The local fixture disables mail and supplies a virtual item
for the cart. Playwright must see the product, email input, cash on delivery,
and Place Order button. The page's HTTP status alone is insufficient.

### 4. Checkpoint and recover

Only run the following destructive test on the disposable lab. It intentionally
changes the site title and moves the front controller. Restoring replaces all
writable disk changes since the checkpoint. Save all evidence on the agent.

```bash
lab_exec sudo systemctl stop whodunit-web mariadb
lab_exec sync
flyctl sprites checkpoint create -o "$ORG" -s "$LAB" --comment golden --json
flyctl sprites checkpoint list -o "$ORG" -s "$LAB" --json
```

Set `GOLDEN` to the returned checkpoint ID. The comment is a human label.

```bash
GOLDEN=v1  # replace with the actual checkpoint ID
lab_exec sudo systemctl start whodunit-web
lab_exec bash -ec 'cd ~/whodunit/site && wp option update blogname BROKEN-SNAPSHOT-CHECK && mv index.php index.php.disabled'
lab_exec curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
lab_exec sudo systemctl stop whodunit-web mariadb
time flyctl sprites restore -o "$ORG" -s "$LAB" --yes "$GOLDEN"
lab_exec systemctl is-active whodunit-web mariadb
lab_exec bash -ec 'cd ~/whodunit/site && test -f index.php && wp option get blogname'
lab_exec /home/sprite/whodunit/.venv/bin/python /home/sprite/whodunit/checkout.py
```

### 5. Verify isolation and control from the agent

The live catalog did not expose a Sprites admin connector. We use native
[service grants](https://docs.fly.io/sprites/sprites-2/internal-network)
from the named agent to the named lab. The agent can execute commands and
restore the lab, so keep the agent private. Neither Sprite needs a Fly token.
The lab should have no Box connection. Apply the
[egress policy](https://docs.fly.io/sprites/sprites-2/egress-policies) from
the workstation. Its first application restarts the lab.

```bash
lab_exec curl -sS -o /dev/null -w '%{http_code}\n' https://example.com/
flyctl sprites grants create -o "$ORG" whodunit-exec --source "$AGENT" --target "$LAB/sprite.exec"
flyctl sprites grants create -o "$ORG" whodunit-restore --source "$AGENT" --target "$LAB/sprite.restore"
lab_exec sudo systemctl stop whodunit-web mariadb
flyctl sprites network-policy set -o "$ORG" "$LAB" --file phase0/lab/deny-all.json --yes
agent_exec sprite-env sprite exec "$LAB" --no-stream -- sudo systemctl stop whodunit-web mariadb
agent_exec sprite-env sprite restore "$LAB" "$GOLDEN"
flyctl sprites network-policy show -o "$ORG" "$LAB" --json
flyctl sprites exec -o "$ORG" -s "$AGENT" --no-port-forward --stdin -- python3 - < phase0/verify_lab.py
flyctl sprites api -o "$ORG" "/v1/sprites/$LAB/policy/network/audit" -H 'Sprites-Api-Version: 2026-12-01'
```

Check for an event with authority `example.com`, decision `deny`, and reason
`policy_denied`. The [audit export](https://docs.fly.io/sprites/api/2026-12-01/network-policy/export-the-egress-audit)
can lag by about a minute. A DNS error alone does not establish why it failed.
The agent writes the screenshot and JSON summary under `~/whodunit/evidence/`.

### Offline verification

```sh
python -m unittest discover -s tests -vb
```

These tests use fixtures and a local HTTP server. Only a live run from
`whodunit-agent` can validate the gateway, Box access, and redirect behavior.
