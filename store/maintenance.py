"""Guard the short file exchange only, on the dedicated disposable shop."""

import os
import re
import subprocess
import threading
from contextlib import contextmanager

from agent.gateway import sha
from agent.snapshots import unpack
from lab.trees import tree_digest
from store.backup import SITE, run


def demo_only():
    if os.getenv("SPRITE_NAME") != "whodunit-store" or SITE.resolve() != SITE:
        raise ValueError("Maintenance is restricted to the demonstration Sprite")


def software(content):
    return tree_digest(sorted(unpack(content).items()))


def table_names():
    names = run("mariadb", "-NB", "whodunit", "-e", "SHOW TABLES").decode().splitlines()
    if "wp_options" not in names or any(
        not re.fullmatch(r"wp_[A-Za-z0-9_]+", n) for n in names
    ):
        raise ValueError("Unknown database layout")
    return sorted(names)


def order_proof():
    # HPOS on the demonstration site. The complete dump includes line items and metadata.
    data = run(
        "mariadb",
        "-NB",
        "whodunit",
        "-e",
        "SELECT * FROM wp_wc_orders WHERE type='shop_order' ORDER BY id",
    )
    count = run(
        "mariadb",
        "-NB",
        "whodunit",
        "-e",
        "SELECT COUNT(*) FROM wp_wc_orders WHERE type='shop_order'",
    )
    return {"count": int(count), "digest": sha(data)}


@contextmanager
def freeze():
    """Require shared table locks. Do not grant global database privileges."""
    demo_only()
    with table_guard() as held:
        yield held


@contextmanager
def table_guard():
    names = table_names()
    sql = (
        "SET SESSION lock_wait_timeout=2; LOCK TABLES "
        + ", ".join(n + " READ" for n in names)
        + ";"
    )
    with subprocess.Popen(
        ["mariadb", "--skip-reconnect", "--unbuffered", "-NB", "whodunit"],
        cwd=SITE,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as client:
        deadline = threading.Timer(90, client.kill)
        deadline.start()

        def held():
            if client.poll() is not None:
                raise RuntimeError("Store lock lost")
            client.stdin.write(b"SELECT 'locked';\n")
            client.stdin.flush()
            if client.stdout.readline().strip() != b"locked" or table_names() != names:
                raise RuntimeError("Store is busy or lock unavailable")

        try:
            client.stdin.write(sql.encode() + b"\n")
            held()
            yield held
            held()
        finally:
            deadline.cancel()
            if client.poll() is None:
                client.terminate()
            client.wait(timeout=5)
