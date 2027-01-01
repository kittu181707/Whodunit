"""The published evidence must keep supporting what the docs say about it."""

import json
import unittest
from pathlib import Path

from agent.gateway import sha

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "evidence"


def recorded(name):
    return json.loads((EVIDENCE / (name + ".json")).read_text(encoding="utf-8"))


def trials(case, fault):
    return [r["outcome"] for r in case["runs"] if r["reverted"] == [fault]]


class Recorded(unittest.TestCase):
    def test_hidden_fault_was_sealed_before_it_was_found(self):
        case = recorded("blind")
        sealed = sha(json.dumps(case["reveal"], sort_keys=True).encode())
        self.assertEqual(sealed, case["commitment"])
        (found,) = case["validated_alternatives"]
        self.assertEqual([found["slug"]], case["reveal"]["faults"])
        self.assertEqual(trials(case, found["slug"]), ["pass", "pass"])
        self.assertEqual(len(case["runs"]), 12)

    def test_two_separate_faults_name_nobody(self):
        case = recorded("independent")
        self.assertEqual(case["verdict"], "inconclusive")
        for fault in case["reveal"]["faults"]:
            self.assertEqual(trials(case, fault), ["fail", "fail"])

    def test_published_conflict_needs_both_plugins(self):
        case = recorded("published")
        self.assertEqual(case["verdict"], "solved")
        self.assertTrue(case["interaction_verified"])
        self.assertEqual(len(case["runs"]), 8)
        for card in case["cards"]:
            self.assertEqual(trials(case, card["slug"]), ["pass", "pass"])


if __name__ == "__main__":
    unittest.main()
