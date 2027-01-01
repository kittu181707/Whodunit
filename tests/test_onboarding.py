"""What a connected shop may send, and who may see it afterwards."""

import datetime as dt
import io
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from test_verified_backups import MemoryBox, browser

from agent import casebook, engine, onboarding, stores
from agent.gateway import sha
from agent.snapshots import bundle, read_pair
from lab.trees import tree_digest
from ops.assess_replay import assess

try:
    from fastapi.testclient import TestClient

    from agent import server

    READY = True
except (ImportError, RuntimeError):
    READY = False

ORIGIN = "https://shop.example/"


def scenario(files, **changes):
    proof = {}
    for path, data in files.items():
        _, section, slug, inner = path.split("/", 3)
        proof.setdefault(f"{section}/{slug}", []).append((inner, data))
    return {
        "format": 3,
        "timestamp": dt.datetime.now(dt.UTC).isoformat(),
        "origin": ORIGIN,
        "name": "Arbitrary shop",
        "currency": "EUR",
        "theme": {"plain": "2"},
        "plugins": {"checkout": "1"},
        "active": ["checkout/main.php"],
        "wordpress": "6.8",
        "php": "8.1.2",
        "products": [{"name": "Manual", "price": "3.50", "virtual": False}],
        "offers": [],
        "software": {k: tree_digest(sorted(v)) for k, v in proof.items()},
    } | changes


def files(version="1", body=b"first"):
    return {
        "wp-content/plugins/checkout/main.php": body + version.encode(),
        "wp-content/themes/plain/style.css": b"body{}",
    }


def packed(members):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return output.getvalue()


def copy(members=None, reason="connected", complaint="", **changes):
    members = members or files()
    return packed(
        {
            "request.json": json.dumps({"reason": reason, "complaint": complaint}),
            "scenario.json": json.dumps(scenario(members, **changes)),
            **members,
        }
    )


class ShopBox(MemoryBox):
    """One Box account shared by every connected shop."""

    shared = None

    def __init__(self, key):
        self.key = key
        self.rows, self.files = ShopBox.shared.rows, ShopBox.shared.files

    def folder(self, *parts):
        parent = f"Stores/{self.key}"
        for part in parts:
            row = self.rows.get(parent, {}).get(part)
            parent = row["id"] if row else self.put(parent, part)
        return parent

    def clear(self):
        self.rows.pop(f"Stores/{self.key}", None)


class Intake(unittest.TestCase):
    def test_private_copy_has_no_database(self):
        ShopBox.shared = MemoryBox()
        box = ShopBox("a")
        content = packed(files())
        s = scenario(files())
        self.assertEqual(onboarding.validate(s), ORIGIN)
        onboarding.validate_content(s, content)
        good, current = read_pair(box, onboarding.upload(box, s, content))
        self.assertIsNone(good)
        self.assertIsNone(current.db)
        with zipfile.ZipFile(io.BytesIO(bundle(current, current, [], "checkout"))) as z:
            self.assertNotIn("db.sql", z.namelist())
            self.assertEqual(json.loads(z.read("scenario.json")), s)

    def test_unknown_or_personal_fields_are_rejected(self):
        for change in [
            {"orders": []},
            {"format": 2},
            {"timestamp": "2020-01-01T00:00:00+00:00"},
            {"origin": "javascript:alert(1)/"},
            {"origin": 'https://shop.example/"onclick='},
            {"active": ["../other"]},
            {"name": "<b>Shop</b>"},
            {"products": [{"name": "x", "price": "3", "virtual": True, "email": "a"}]},
            {"products": [{"name": "a@b.example", "price": "3", "virtual": True}]},
        ]:
            with self.subTest(change), self.assertRaises(ValueError):
                onboarding.validate(scenario(files()) | change)

    def test_child_theme_needs_its_parent(self):
        members = files() | {
            "wp-content/themes/plain/style.css": b"/* Template: base */",
            "wp-content/themes/base/style.css": b"body{}",
        }
        s = scenario(members, template="base", checkout="classic")
        self.assertEqual(onboarding.validate(s), ORIGIN)
        onboarding.validate_content(s, packed(members))
        for change in [{"template": "other"}, {"template": "../x"}, {"checkout": "x"}]:
            with self.subTest(change), self.assertRaises(ValueError):
                onboarding.validate(s | change)
        del members["wp-content/themes/base/style.css"]
        with self.assertRaises(ValueError):
            onboarding.validate_content(s, packed(members))

    def test_lab_uses_the_checkout_the_shop_uses(self):
        ShopBox.shared = MemoryBox()
        box = ShopBox("a")
        for kind in ("classic", "block", None):
            s = scenario(files(), **({"checkout": kind} if kind else {}))
            _, current = read_pair(box, onboarding.upload(box, s, packed(files())))
            with zipfile.ZipFile(
                io.BytesIO(bundle(current, current, [], "checkout"))
            ) as z:
                config = json.loads(z.read("config.json"))
            self.assertIs(config["classic"], kind == "classic")

    def test_files_must_match_their_fingerprints(self):
        with self.assertRaisesRegex(ValueError, "changed while"):
            onboarding.validate_content(
                scenario(files()), packed(files(body=b"different"))
            )
        unsafe = files() | {"wp-content/plugins/checkout/../../../x.php": b"x"}
        with self.assertRaises(ValueError):
            onboarding.validate_content(scenario(files()), packed(unsafe))

    def test_plugin_template_can_be_paired(self):
        code = (
            Path(__file__).parents[1] / "wordpress/whodunit/whodunit.php"
        ).read_text()
        self.assertEqual(code.count("const WHODUNIT_LINK = '';"), 1)
        self.assertEqual(code.count("check_admin_referer"), 1)


@unittest.skipUnless(
    READY, "Install requirements.txt and httpx to test shop connections"
)
class Connected(unittest.TestCase):
    """The real endpoints, casebook and investigation. Only Box and the browser are replaced."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.home = root / "cases"
        self.home.mkdir()
        self.broken = set()
        self.resets = 0
        ShopBox.shared = MemoryBox()

        def trial(snapshot, good, swap, kind, output, baseline, wanted):
            output.mkdir(parents=True)
            (output / "checkout.webm").write_bytes(b"video")
            plugin = dict(snapshot.m["plugins"])
            for slug in swap:
                plugin[slug] = good.m["plugins"].get(slug)
            result = browser() | {"lab": {"wordpress": "7.2", "php": "8.5.1"}}
            if plugin.get("checkout") in self.broken:
                result |= {"outcome": "fail", "step": "Place order"}
                result["steps"] = result["steps"][:-1]
                result.pop("total")
            return result

        def reset():
            self.resets += 1

        clock = iter(
            dt.datetime.now(dt.UTC) + dt.timedelta(seconds=n) for n in range(10_000)
        )

        class Inline:
            def __init__(self, target, daemon):
                self.start = target

        for target, name, value in [
            (stores, "ROOT", root / "stores"),
            (stores, "HOME", self.home),
            (casebook, "HOME", self.home),
            (server, "HOME", self.home),
            (server, "DATA", self.home),
            (server, "READONLY", False),
            (casebook, "stamp", lambda: next(clock)),
            (casebook, "trial", trial),
            (casebook, "reset", reset),
            (onboarding, "Workspace", ShopBox),
            (server.threading, "Thread", Inline),
        ]:
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch("agent.planner.connections", return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def browser(self):
        return TestClient(
            server.app,
            base_url="https://board.test",
            headers={"origin": "https://board.test", "x-whodunit": "board"},
        )

    def connect(self):
        page = self.browser()
        self.assertEqual(page.post("/api/store").status_code, 201)
        with zipfile.ZipFile(
            io.BytesIO(page.get("/wordpress/whodunit.zip").content)
        ) as z:
            code = z.read("whodunit/whodunit.php").decode()
        token = re.search(r"https://board\.test/#connect=(wd_\w+_[\w-]+)';", code)[1]
        return page, token

    def send(self, token, raw, part=None, upload="a" * 32, digest=None):
        pieces = [raw[i : i + stores.PART] for i in range(0, len(raw), stores.PART)]
        shop = TestClient(server.app, base_url="https://board.test")
        for n, data in enumerate(pieces, 1):
            reply = shop.post(
                "/api/store/copy",
                content=data,
                headers={
                    "x-whodunit-store": token,
                    "x-whodunit-upload": upload,
                    "x-whodunit-part": part or f"{n}/{len(pieces)}",
                    "x-whodunit-sha256": digest or sha(raw),
                },
            )
        return reply

    def mine(self, page):
        return page.get("/api/board?mine=1").json()

    def test_connect_watch_find_and_offer_the_earlier_version(self):
        page, token = self.connect()
        self.assertEqual(self.mine(page)["store"]["state"], "waiting")
        self.assertEqual(self.send(token, copy()).json(), {"state": "queued"})
        board = self.mine(page)
        self.assertEqual(board["store"]["state"], "ready")
        self.assertEqual(board["store"]["health"], "Checkout passed")
        self.assertIn(
            "WordPress 6.8 and PHP 8.1.2", " ".join(board["cases"][0]["events"])
        )

        self.broken = {"2"}
        raw = copy(files("2"), "update", plugins={"checkout": "2"})
        self.assertEqual(self.send(token, raw).status_code, 200)
        store = self.mine(page)["store"]
        self.assertEqual(store["health"], "Checkout failed")
        self.assertEqual(
            (store["fix"]["slug"], store["fix"]["from"], store["fix"]["to"]),
            ("checkout", "2", "1"),
        )
        self.assertEqual(self.resets, 2)
        earlier = TestClient(server.app, base_url="https://board.test").get(
            "/api/store/plugin/" + store["fix"]["case"],
            headers={"x-whodunit-store": token},
        )
        with zipfile.ZipFile(io.BytesIO(earlier.content)) as z:
            self.assertEqual(z.read("checkout/main.php"), b"first1")
            self.assertEqual(z.namelist(), ["checkout/main.php"])

    def test_clearing_the_board_keeps_connected_shops_and_deletes_nothing(self):
        page, token = self.connect()
        self.send(token, copy())
        demo = self.home / "20260101T000000Z-abcd"
        demo.mkdir()
        (demo / "report.json").write_text(json.dumps({"id": demo.name}))
        box = Mock()
        with patch.object(casebook, "Box", return_value=box), patch("builtins.print"):
            casebook.shelve()
        (kept,) = (self.home.parent / "shelved").glob("*/*/report.json")
        self.assertEqual(kept.parent.name, demo.name)
        self.assertFalse(demo.exists())
        self.assertEqual(len(self.mine(page)["cases"]), 1)
        box.folder.assert_called_once_with("Solved")
        box.remove.assert_not_called()

    def test_unchanged_shop_is_checked_twice_not_four_times(self):
        page, token = self.connect()
        self.send(token, copy())
        self.send(token, copy(reason="manual"))
        self.assertEqual(len(self.mine(page)["cases"][0]["runs"]), 2)

    def test_theme_change_does_not_block_a_plugin_verdict(self):
        page, token = self.connect()
        self.send(token, copy())
        self.broken = {"2"}
        members = files("2") | {"wp-content/themes/plain/style.css": b"new"}
        self.send(
            token,
            copy(members, "update", plugins={"checkout": "2"}, theme={"plain": "3"}),
        )
        case = self.mine(page)["cases"][0]
        self.assertEqual(case["verdict"], "solved")
        self.assertIn("theme", " ".join(case["events"]))

    def test_theme_change_alone_sets_a_new_reference(self):
        page, token = self.connect()
        self.send(token, copy())
        members = files() | {"wp-content/themes/plain/style.css": b"new"}
        self.send(token, copy(members, "daily", theme={"plain": "3"}))
        case = self.mine(page)["cases"][0]
        self.assertEqual(case["verdict"], "healthy")
        self.assertIn("new verified reference", case["detail"])

    def test_cases_are_invisible_to_everyone_else(self):
        page, token = self.connect()
        self.send(token, copy())
        case = self.mine(page)["cases"][0]["id"]
        other, _ = self.connect()
        for visitor in (self.browser(), other):
            for query in ("", "?mine=1", "?include=" + case, "?mine=1&include=" + case):
                text = visitor.get("/api/board" + query).text
                self.assertNotIn(case, text)
                self.assertNotIn("shop.example", text)
            for path in (
                f"/evidence/{case}/1/checkout.webm",
                "/api/discussion/" + case,
            ):
                self.assertEqual(visitor.get(path).status_code, 404)
            asked = visitor.post("/api/discussion/" + case, json={"text": "Why?"})
            self.assertEqual(asked.status_code, 404)
        self.assertEqual(
            page.get(f"/evidence/{case}/1/checkout.webm").content, b"video"
        )
        self.assertEqual(
            page.post("/api/discussion/" + case, json={"text": "Why?"}).status_code, 200
        )
        self.assertNotIn(token, self.mine(page) and page.get("/api/board?mine=1").text)

    def test_one_shop_cannot_use_another_shops_key_or_fix(self):
        page, token = self.connect()
        self.send(token, copy())
        self.broken = {"2"}
        self.send(token, copy(files("2"), "update", plugins={"checkout": "2"}))
        fix = self.mine(page)["store"]["fix"]
        _, other = self.connect()
        shop = TestClient(server.app, base_url="https://board.test")
        for key, code in ((other, 404), (token[:-1] + "!", 401), ("", 401)):
            reply = shop.get(
                "/api/store/plugin/" + fix["case"], headers={"x-whodunit-store": key}
            )
            self.assertEqual(reply.status_code, code)
        wrong = self.send(token, copy(origin="https://another.example/"))
        self.assertEqual(wrong.status_code, 422)
        self.assertIn("another shop", wrong.json()["detail"])

    def test_damaged_and_hostile_uploads_start_nothing(self):
        page, token = self.connect()
        good = copy()
        for reply in [
            self.send(token, good, digest="0" * 64),
            self.send(token, good, part="2/2"),
            self.send(token, good, part="x"),
            self.send(token, good, upload="../../etc"),
            self.send(token, b"not a zip"),
            self.send(token, packed({"request.json": "[]", "scenario.json": "[]"})),
            self.send(token, copy(reason="anything")),
            self.send(token, copy(complaint="Write to jo@example.com")),
            self.send(token, copy(complaint="My blog is missing")),
        ]:
            self.assertEqual(reply.status_code, 422, reply.text)
        self.assertEqual(self.mine(page)["cases"], [])

    def test_daily_limit(self):
        _, token = self.connect()
        with patch.object(stores, "COPIES_PER_DAY", 1):
            self.assertEqual(self.send(token, copy()).status_code, 200)
            again = self.send(token, copy(reason="manual"))
        self.assertEqual(again.status_code, 422)
        self.assertIn("tomorrow", again.json()["detail"])

    def test_disconnect_deletes_copies_cases_and_key(self):
        page, token = self.connect()
        self.send(token, copy())
        self.assertTrue(ShopBox.shared.rows)
        self.assertEqual(page.post("/api/store/disconnect").status_code, 200)
        self.assertEqual(list(self.home.glob("*/report.json")), [])
        self.assertFalse([k for k in ShopBox.shared.rows if k.startswith("Stores/")])
        self.assertEqual(self.send(token, copy()).status_code, 401)

    def test_other_websites_cannot_act_for_the_owner(self):
        page, _ = self.connect()
        for path in ("/api/store", "/api/store/open", "/api/store/disconnect"):
            reply = page.post(
                path, json={"token": "x"}, headers={"origin": "https://evil.test"}
            )
            self.assertEqual(reply.status_code, 403)

    def test_link_opens_the_private_view_in_another_browser(self):
        page, token = self.connect()
        self.send(token, copy())
        second = self.browser()
        self.assertEqual(
            second.post("/api/store/open", json={"token": token}).status_code, 200
        )
        self.assertEqual(self.mine(second)["cases"], self.mine(page)["cases"])
        cookie = second.post("/api/store/open", json={"token": token}).headers[
            "set-cookie"
        ]
        for flag in ("HttpOnly", "Secure", "SameSite=strict"):
            self.assertIn(flag, cookie)

    def test_connected_cases_do_not_disturb_the_demo_patrol(self):
        _, token = self.connect()
        self.send(token, copy())
        case = {"id": "20991231T000000Z-abcd", "state_key": "k", "source": "nightly"}
        self.assertIsNone(casebook.previous_incident(self.home, case))


class IndependentIncident(unittest.TestCase):
    def test_archived_trials_support_pair(self):
        data = json.loads(
            (Path(__file__).parents[1] / "docs/evidence/replay.json").read_text()
        )
        case = assess(data)
        self.assertTrue(case["interaction_verified"])
        self.assertIn("undoing both changes", case["detail"])
        self.assertEqual(len(case["validated_alternatives"]), 2)
        self.assertEqual(len(case["runs"]), 8)
        with self.assertRaises(ValueError):
            assess(data[:-1])


class LabReset(unittest.TestCase):
    def test_reset_retries_then_reports(self):
        failed = type("Result", (), {"returncode": 1})
        with (
            patch.object(engine, "remote"),
            patch.object(engine.time, "sleep"),
            patch.object(engine.subprocess, "run", return_value=failed) as run,
            self.assertRaises(RuntimeError),
        ):
            engine.reset()
        self.assertEqual(run.call_count, 3)
