"""Mirror a limited projection of the store's Box journal for the private case board."""

import json
import re

from agent.casebook import write
from agent.engine import HOME
from agent.gateway import Box


def fetch(box, case):
    token = case["id"]
    folder = box.folder("Repairs", token)
    rows = {r["name"]: r for r in box.items(folder)}
    for phase in [
        "manual intervention",
        "restored checkout passed",
        "original files restored checkout unresolved",
        "original files restored",
        "verified",
        "rejected",
        "recovering",
        "awaiting check",
        "switching",
        "pending",
    ]:
        name = phase.replace(" ", "-") + ".json"
        if name not in rows:
            continue
        record = json.loads(box.get(rows[name]["id"], 32_000))
        plan = record["plan"]
        if (
            record["phase"] != phase
            or plan["case"] != token
            or case["manifest_sha256"] != plan["manifest"]
            or not any(
                a["slug"] == plan["slug"]
                and a["from"] == plan["from"]
                and a["to"] == plan["to"]
                for a in case["validated_alternatives"]
            )
        ):
            raise ValueError("Unexpected receipt")
        return {
            "phase": phase,
            "slug": plan["slug"],
            "from": plan["from"],
            "to": plan["to"],
            "folder": folder,
            "check": record.get("post_check"),
            "recovery_check": record.get("recovery_check"),
            "database_unchanged": record.get("database_unchanged"),
            "preserved_orders": record.get("preserved_orders"),
        }
    raise ValueError("No matching receipt")


def sync(token):
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{4}", token):
        raise ValueError("Unknown case")
    root = HOME / token
    case = json.loads((root / "report.json").read_text(encoding="utf-8"))
    if case.get("stage") != "Complete" or case["id"] != token:
        raise ValueError("Case unavailable")
    receipt = fetch(Box(), case)
    write(root / "repair.json", receipt)
    print("Synced operator receipt", receipt["phase"])


if __name__ == "__main__":
    import sys

    sync(sys.argv[1])
