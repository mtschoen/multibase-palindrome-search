"""Tests for proof_checks at small sizes, with negative controls that must be caught.

The proof concerns MuditAtrey's search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT).
"""

import unittest
from unittest import mock

from experiments.dual_lattice import proof_checks


def quietly(function, *arguments):
    with mock.patch('builtins.print'):
        return function(*arguments)


class ProofChecksTests(unittest.TestCase):
    def test_small_run_passes(self):
        with mock.patch.multiple(proof_checks, PREFIX_TRIALS=2000, WINDOW_TRIALS=200):
            self.assertEqual(quietly(proof_checks.main, ['64', '24']), 0)

    def test_a_prefix_one_digit_too_long_is_caught(self):
        original = proof_checks.shared_prefix_code
        with mock.patch.object(proof_checks, 'shared_prefix_code', lambda low, width: original(low, width) + 1):
            self.assertFalse(quietly(proof_checks.check_prefix_random, 2000))
        # The DFS check alone would not catch it: for B >= 5 no bi-palindrome is a decimal palindrome, so its
        # pruned-subtree test is vacuous (docs/VERIFICATION.md says so); the prefix lemma check is the one that bites.

    def test_a_wrong_orbit_count_is_caught(self):
        with mock.patch.object(proof_checks.orbits, 'expected_free_orbit_count', lambda bits: -1):
            self.assertFalse(quietly(proof_checks.check_structure, 8))

    def test_decimal_palindrome(self):
        self.assertEqual([proof_checks.is_decimal_palindrome(number) for number in (7, 121, 120, 1001)],
                         [True, True, False, True])


if __name__ == '__main__':
    unittest.main()
