import json
import unittest
from pathlib import Path

from gateway import sha
from ops.observations import project


def observed(name):
    source = (
        Path(__file__).resolve().parents[1] / "docs" / "live-checks" / (name + ".json")
    )
    return json.loads(source.read_text(encoding="utf-8"))


class RecordedChecks(unittest.TestCase):
    def test_blind_commitment_and_individual_confirmation(self):
        case = observed("blind")
        self.assertEqual(
            sha(json.dumps(case["reveal"], sort_keys=True).encode()), case["commitment"]
        )
        self.assertEqual(case["verdict"], "solved")
        (alternative,) = case["validated_alternatives"]
        self.assertEqual([alternative["slug"]], case["reveal"]["faults"])
        rows = case["runs"]
        self.assertLessEqual(len(rows), 12)
        self.assertGreater(len(rows[0]["reverted"]), 4)
        self.assertTrue(
            any(1 < len(r["reverted"]) < len(rows[0]["reverted"]) for r in rows)
        )
        self.assertEqual(
            [r["outcome"] for r in rows[:4]], ["pass", "pass", "fail", "fail"]
        )
        trials = [r for r in rows if r["n"] in alternative["trials"]]
        self.assertEqual(len(trials), 2)
        for r in trials:
            self.assertEqual(r["reverted"], case["reveal"]["faults"])
            self.assertEqual(r["outcome"], "pass")
            self.assertEqual(r["totals"], rows[0]["totals"])

    def test_inconclusive_on_two_independent_failures(self):
        case = observed("independent")
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertFalse(case.get("validated_alternatives"))
        self.assertEqual(len(case["reveal"]["faults"]), 2)
        for fault in case["reveal"]["faults"]:
            outcomes = [r["outcome"] for r in case["runs"] if r["reverted"] == [fault]]
            self.assertEqual(outcomes, ["fail", "fail"])
        case["baseline"] = {"totals": case["runs"][0]["totals"]}
        project(case)
        case["reveal"]["faults"].pop()
        with self.assertRaises(ValueError):
            project(case)

    def test_incomplete_or_inconsistent_captures_rejected(self):
        case = observed("blind")
        case["baseline"] = {"totals": case["runs"][0]["totals"]}
        with self.assertRaises(ValueError):
            project(case | {"runs": case["runs"][:-1]})
        case["runs"][1]["totals"] = {}
        with self.assertRaises(ValueError):
            project(case)
