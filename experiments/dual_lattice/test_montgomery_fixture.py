"""The committed Montgomery edge fixture (tests/montgomery_edges.fixture) must equal what its generator computes.

The arithmetic the fixture checks ports MuditAtrey's dual_pass residues
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT); `sh build.sh check-dual` runs the native side.
"""

import unittest
from unittest import mock

from experiments.dual_lattice import montgomery_fixture


class FixtureTests(unittest.TestCase):
    def test_committed_fixture_matches_the_generator(self):
        with mock.patch('builtins.print'):
            self.assertEqual(montgomery_fixture.main(['--check']), 0)

    def test_every_exponent_and_edge_is_present(self):
        lines = [line.split() for line in montgomery_fixture.fixture_lines()[1:]]
        self.assertEqual({int(fields[1]) for fields in lines}, set(range(2, 110)))
        self.assertEqual(len(lines), 108 * 14)
        top = (1 << 512) - 1
        first = next(fields for fields in lines if fields[0] == 'reduce')
        exponent, value, expected = int(first[1]), int(first[2], 16), int(first[3], 16)
        self.assertEqual((exponent, value, expected), (2, top, top % 25))


if __name__ == '__main__':
    unittest.main()
