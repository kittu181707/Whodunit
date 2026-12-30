"""Operator-only test stimulus. Never imported by the investigator."""

import json

from store.backup import SITE, archive, run, schema, settings, sha


def introduce():
    # A WP-CLI bootstrap can refresh theme caches before the experiment starts.
    home = run(
        "mariadb",
        "whodunit",
        "-NB",
        "-e",
        "SELECT option_value FROM wp_options WHERE option_name='home'",
    )
    if home.strip() != b"http://127.0.0.1:8080":
        raise ValueError("Disposable fixture only")
    target = SITE / "wp-content/plugins/guest-offers/offers.php"
    before = target.read_bytes()
    if before != (SITE.parent / "showcase/demo/guest-offers/offers.php").read_bytes():
        raise ValueError("Expected the original demo fixture")
    # Regression: a missing membership flag unexpectedly means members only.
    after = before.replace(b"Version: 1.0.0", b"Version: 1.1.0").replace(
        b"!== 'yes'", b"=== 'no'"
    )
    previous = schema()
    temp = target.with_suffix(".tmp")
    temp.write_bytes(after)
    run("php", "-l", str(temp))
    temp.replace(target)
    observation = {
        "schema": schema(),
        "archive": sha(archive(settings(run)[0])),
        "changes": {
            "guest-offers": {
                "from": "1.0.0",
                "to": "1.1.0",
                "migration": schema() != previous,
            }
        },
    }
    (SITE.parent / "update-observation.json").write_text(json.dumps(observation))
    print(observation["changes"])


if __name__ == "__main__":
    introduce()
