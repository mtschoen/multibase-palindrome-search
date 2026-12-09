"""Rule boundaries of the prune oracle: strict firing, brute-force detector, prefixes."""

import json
import unittest

from experiments.dual_lattice import oracle_rules, prune_oracle
from experiments.dual_lattice.oracle_check import CheckOptions
from experiments.dual_lattice.oracle_orbits import build_length
from experiments.dual_lattice.oracle_rules import (
    PlanLevel, brute_force_subtree, is_weak_palindrome, justify_prune)
from experiments.dual_lattice.oracle_test_tree import (
    TreeWalk, make_test_plan, make_window, sibling_value)


class RuleBoundaryTests(unittest.TestCase):
    """The strict firing boundary, the brute-force detector and reported prefixes."""

    @classmethod
    def setUpClass(cls):
        cls.cases = []
        for bits in (59, 64, 67, 79):
            plan_levels = make_test_plan(bits)
            walk = TreeWalk(bits, plan_levels).run()
            cls.cases += [(walk, plan_levels, entry) for entry in walk.prunes]

    def test_window_fires_only_strictly_above_span(self):
        checked = 0
        for walk, plan_levels, entry in self.cases:
            if entry["rule"] != "dual":
                continue
            level = plan_levels[entry["depth"]]
            modulus = 5 ** level.modulus_exponent
            lambda_value, negabs, _ = level.windows[entry["window"]]
            structure = walk.structure
            node = sibling_value(structure, entry["digits"], entry["depth"] - 1, None)
            child = sibling_value(structure, entry["digits"], entry["depth"], None)
            target = (int(str(node)[:level.modulus_exponent][::-1]) - child) % modulus
            residue = (lambda_value * target + negabs) % modulus
            exact_span = make_window(lambda_value, structure.masks_deeper_than(entry["depth"]),
                                     modulus)[2]
            self.assertGreater(residue, exact_span)
            for span, expected in ((residue, False), (residue - 1, True)):
                single = PlanLevel(level.level, level.modulus_exponent, level.undecided,
                                   [(lambda_value, negabs, span)])
                verdict = justify_prune(walk.bits, entry["depth"], entry["digits"], "dual",
                                        plan_level=single, window_index=0)
                self.assertEqual(verdict.justified, expected, (span, residue, entry))
            checked += 1
        self.assertGreater(checked, 50)

    def test_brute_force_detector_flags_palindromes_and_weak_palindromes(self):
        report = brute_force_subtree(100, [1, 10], 0)
        self.assertEqual(report["enumerated"], 4)
        self.assertEqual(sorted(report["palindromes"]), [101, 111])
        report = brute_force_subtree(123400, [21], 2)
        self.assertEqual(report["weak_palindromes"], [123421])
        self.assertEqual(report["violations"], 1)
        self.assertEqual(brute_force_subtree(123400, [21], 3)["violations"], 0)
        self.assertTrue(is_weak_palindrome(123421, 2))
        self.assertFalse(is_weak_palindrome(123421, 3))
        self.assertIn("skipped", brute_force_subtree(1, [1] * 21, 0, limit=1 << 20))

    def test_brute_force_violation_turns_a_justified_prune_into_a_refusal(self):
        walk, _, entry = next(case for case in self.cases if case[2]["rule"] == "two_adic"
                              and case[2]["deeper_orbits"] <= 10)
        arguments = (walk.bits, entry["depth"], entry["digits"], "two_adic")
        self.assertTrue(justify_prune(*arguments, brute_force=True).justified)
        planted = sibling_value(walk.structure, entry["digits"], entry["depth"], None) + \
            walk.structure.masks_deeper_than(entry["depth"])[0]
        original = oracle_rules.is_decimal_palindrome
        oracle_rules.is_decimal_palindrome = lambda value: value == planted or original(value)
        try:
            verdict = justify_prune(*arguments, brute_force=True)
        finally:
            oracle_rules.is_decimal_palindrome = original
        self.assertFalse(verdict.justified)
        self.assertEqual(verdict.details["brute_force"]["palindromes"], [planted])

    def test_brute_force_skips_are_counted(self):
        _, _, small = next(case for case in self.cases if case[2]["rule"] == "two_adic"
                           and case[2]["deeper_orbits"] <= 10)
        large = {"bits": 96, "depth": 0, "rule": "two_adic",
                 "digits": [build_length(96).forced_one_mask & 15]}
        self.assertGreater(len(build_length(96).masks_deeper_than(0)), 20)
        lines = [json.dumps({key: item[key] for key in ("bits", "depth", "rule", "digits")})
                 for item in (large, small)]
        summary = prune_oracle.check_lines(
            lines, prune_oracle.PlanDirectory(None),
            CheckOptions(brute_force_below=100, require_header=False))
        self.assertEqual(summary["brute_force_skipped"], 1)
        self.assertEqual(summary["brute_forced"], 1)

    def test_reported_prefix_must_be_lemma_c_and_large_enough(self):
        two_adic = next(case for case in self.cases if case[2]["rule"] == "two_adic")
        walk, _, entry = two_adic
        arguments = (walk.bits, entry["depth"], entry["digits"], "two_adic")
        for reported, consistent in ((entry["prefix"], True), (0, False),
                                     (entry["prefix"] + 1, False)):
            verdict = justify_prune(*arguments, reported_prefix=reported)
            self.assertEqual(verdict.details["reported_prefix_consistent"], consistent, reported)
        walk, plan_levels, entry = next(case for case in self.cases if case[2]["rule"] == "dual")
        level = plan_levels[entry["depth"]]
        for reported, consistent in ((entry["prefix"], True), (0, False),
                                     (level.modulus_exponent - 1, False)):
            verdict = justify_prune(walk.bits, entry["depth"], entry["digits"], "dual",
                                    plan_level=level, window_index=entry["window"],
                                    reported_prefix=reported)
            self.assertEqual(verdict.details["reported_prefix_consistent"], consistent, reported)



if __name__ == "__main__":
    unittest.main()
