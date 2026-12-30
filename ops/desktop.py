"""Owner-side companion. Runs only under the existing Windows/Fly operator."""

import json
import re
import sqlite3
import subprocess
import threading
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace

from ops import owner
from store.repair import digest

DEMO_ORG = owner.DEMO_ORG
# Fixed read-only projection. No owner input becomes executable code.
FEED = """import os,sys,json
os.chdir('/home/sprite/whodunit/app')
sys.path.insert(0,os.getcwd())
from server import cases
from companion import owner_feed
print(json.dumps(owner_feed(cases(full=True))))
"""


def notify(kind):
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(Path(__file__).with_name("notice.ps1")),
            kind,
        ],
        check=True,
        timeout=25,
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return "confirmed" if result.stdout.strip() == "confirmed" else "attempted"


class Desktop:
    def __init__(self, path, fly, deliver=notify):
        self.path = path
        self.fly = fly
        self.deliver = deliver
        self.refresh_lock = threading.Lock()
        self.restoring = False
        self.feed = None
        self.error = None
        self.stop = threading.Event()
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS prefs(enabled INTEGER NOT NULL);
            INSERT INTO prefs SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM prefs);
            CREATE TABLE IF NOT EXISTS notices(id TEXT PRIMARY KEY, kind TEXT, status TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, slug TEXT, plan TEXT, status TEXT, step TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def settings(self, enabled):
        with self.db() as db:
            # Enabling delivery starts with future changes only.
            if enabled and not db.execute("SELECT enabled FROM prefs").fetchone()[0]:
                for event in (self.feed or {}).get("events", []):
                    db.execute(
                        "INSERT OR IGNORE INTO notices(id,kind,status) VALUES(?,?,'previous')",
                        (event["id"], event["kind"]),
                    )
            db.execute("UPDATE prefs SET enabled=?", (int(enabled),))

    def snapshot(self):
        with self.db() as db:
            return {
                "enabled": bool(db.execute("SELECT enabled FROM prefs").fetchone()[0]),
                "notifications": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM notices WHERE status!='previous' ORDER BY rowid DESC LIMIT 8"
                    )
                ],
                "jobs": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,slug,status,step,stamp FROM jobs ORDER BY rowid DESC LIMIT 8"
                    )
                ],
                "feed": self.feed,
                "error": self.error,
            }

    def send(self, key, kind):
        if kind not in ("incident", "repair", "attention", "test"):
            raise ValueError("Unsupported event")
        with self.db() as db:
            if not db.execute("SELECT enabled FROM prefs").fetchone()[0]:
                return "off"
            # Reserve before dispatch. A crash after handoff cannot replay a toast.
            if not db.execute(
                "INSERT OR IGNORE INTO notices(id,kind,status) VALUES(?,?,'attempted')",
                (key, kind),
            ).rowcount:
                return "duplicate"
        try:
            status = self.deliver(kind)
            if status not in ("attempted", "confirmed"):
                status = "unsuccessful"
        except (OSError, subprocess.SubprocessError):
            status = "unsuccessful"
        with self.db() as db:
            db.execute("UPDATE notices SET status=? WHERE id=?", (status, key))
        return status

    def refresh(self):
        if not self.refresh_lock.acquire(blocking=False):
            return
        try:
            args = SimpleNamespace(org=DEMO_ORG, fly=self.fly)
            response = owner.invoke(
                args, "agent", ["/home/sprite/whodunit/.venv/bin/python", "-c", FEED]
            )
            data = json.loads(response)
            self.feed = data
            self.error = None
            for event in data["events"]:
                self.send(event["id"], event["kind"])
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            self.error = (
                "Could not reach the private agent. The last view may be stale."
            )
        finally:
            self.refresh_lock.release()

    def monitor(self):
        try:
            self.reconcile()
        finally:
            self.restoring = False
        self.refresh()
        while not self.stop.wait(300):
            if self.snapshot()["enabled"]:
                self.refresh()

    def progress(self, case, step, status="running"):
        with self.db() as db:
            db.execute(
                "UPDATE jobs SET status=?,step=?,stamp=CURRENT_TIMESTAMP WHERE id=?",
                (status, step, case),
            )

    def note_phase(self, case, phase):
        if self.feed:
            for item in self.feed["cases"]:
                if item["case"] == case:
                    item["phase"] = phase

    def run(self, a, report):
        if a.org != DEMO_ORG:
            raise ValueError("Private demo only")
        a.supervised = True
        if a.action not in ("approve", "recover"):
            result = owner.main(a, report)
            self.note_phase(a.case, result["phase"])
            return result
        with self.db() as db:
            db.execute(
                "INSERT OR REPLACE INTO jobs(id,slug,plan,status,step) VALUES(?,?,?,'running','Saving decision')",
                (a.case, a.slug, a.value),
            )

        def update(step):
            self.progress(a.case, step)
            report(step)

        try:
            result = owner.main(a, update)
        except Exception:
            self.progress(
                a.case, "Review the store journal. Live state is unknown.", "paused"
            )
            self.send(a.case + "/paused", "attention")
            raise
        self.progress(
            a.case,
            result["phase"],
            "paused" if result["phase"] == "manual intervention" else "complete",
        )
        self.note_phase(a.case, result["phase"])
        self.send(a.case + "/" + result["phase"], "repair")
        return result

    def reconcile(self):
        with self.db() as db:
            rows = list(db.execute("SELECT * FROM jobs WHERE status='running'"))
        for job in rows:
            args = SimpleNamespace(
                case=job["id"],
                org=DEMO_ORG,
                fly=self.fly,
                value=job["plan"],
                slug=job["slug"],
            )
            try:
                result = resume(
                    args, lambda step, case=args.case: self.progress(case, step)
                )
                self.progress(args.case, result["phase"], "complete")
                self.send(args.case + "/" + result["phase"], "repair")
            except (
                ValueError,
                RuntimeError,
                OSError,
                KeyError,
                TypeError,
                StopIteration,
                subprocess.SubprocessError,
            ):
                self.progress(
                    args.case,
                    "Interrupted. Review the journal before continuing.",
                    "paused",
                )
                self.send(args.case + "/paused", "attention")


def resume(a, progress):
    """Never replay an approval, even if the desktop died before dispatch."""
    if a.org != DEMO_ORG or not re.fullmatch("[0-9a-f]{64}", a.value):
        raise ValueError("Unsupported job")
    record = owner.operator(a, "status")
    plan = record["plan"]
    if (
        plan["case"] != a.case
        or plan["slug"] != a.slug
        or digest(plan) != a.value
        or record.get("approval") != a.value
    ):
        raise ValueError("Decision could not be bound")
    phase = record["phase"]
    if phase in ("switching", "recovering", "awaiting check"):
        if record.get("verification_error"):
            raise ValueError("Verification interrupted. Review the journal")
        progress("Checking the interrupted exchange before restoring original files")
        record = owner.operator(a, "recover", a.value)
    if record["phase"] == "original files restored":
        return owner.check_restored(a, progress)
    if record["phase"] not in (
        "verified",
        "restored checkout passed",
        "original files restored checkout unresolved",
    ):
        raise ValueError("Manual review required")
    owner.sync(a)
    return record
