import unittest

from test_detective import evaluate


class BoundedSearch(unittest.TestCase):
    def test_isolates_every_single_change_through_eight(self):
        for n in range(5, 9):
            for culprit in range(1, n + 1):
                slug = f"p{culprit}"
                case = evaluate(
                    lambda latest, swap, num, key=slug: (
                        "fail" if latest and key not in swap else "pass"
                    ),
                    n,
                )
                self.assertLessEqual(len(case["runs"]), 12)
                self.assertEqual(case["verdict"], "solved")
                self.assertEqual(case["validated_alternatives"][0]["slug"], slug)
                self.assertTrue(
                    all(row["reverted"] == [slug] for row in case["runs"][-2:])
                )

    def test_no_guess_when_budget_expires(self):
        case = evaluate(
            lambda latest, swap, num: "pass" if "p1" in swap else "fail", 64
        )
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertEqual(len(case["runs"]), 12)
        self.assertFalse(any(c["status"] == "guilty" for c in case["cards"]))

    def test_two_independent_failures(self):
        for n in (3, 6, 10):
            case = evaluate(
                lambda latest, swap, num: (
                    "pass" if {"p1", "p3"} <= set(swap) else "fail"
                ),
                n,
            )
            self.assertEqual(case["verdict"], "inconclusive")
            self.assertNotIn("validated_alternatives", case)

    def test_conflicting_joint_evidence(self):
        case = evaluate(
            lambda latest, swap, num: (
                "pass" if not latest or swap in (["p1"], ["p2"]) else "fail"
            ),
            3,
        )
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertFalse(any(c["status"] == "guilty" for c in case["cards"]))

    def test_flaky_half(self):
        case = evaluate(
            lambda latest, swap, num: "pass" if not latest or num == 5 else "fail", 7
        )
        self.assertEqual(case["verdict"], "inconclusive")
        self.assertEqual(len(case["runs"]), 6)
