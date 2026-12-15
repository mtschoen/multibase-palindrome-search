"""Tests for plan_table_check: the C plan tables against independent Python values, with negative controls.

The tables re-derive MuditAtrey's tp_orbits_build and hexplan_prepare
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT). The native test builds tests/plan_table_dump.c with clang
into bin/dual_lattice/audit (a test-only program; no production binary is touched) and skips without clang.
"""

import shutil
import unittest

from experiments.dual_lattice import plan_table_check

FIRST, LAST = 1, 160


def corrupt(text, kind, field, transform):
    """Apply transform to the first `kind` line's field (the first one whose value changes)."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        parts = line.split()
        if not parts or parts[0] != kind:
            continue
        for position, part in enumerate(parts):
            name, _, value = part.partition('=')
            if name == field and transform(value) != value:
                parts[position] = '%s=%s' % (name, transform(value))
                lines[index] = ' '.join(parts)
                return '\n'.join(lines) + '\n'
    raise AssertionError('no %s line with a %s field to corrupt' % (kind, field))


def flip_low_bit(hex_text):
    return '%x' % (int(hex_text, 16) ^ 1)


@unittest.skipUnless(shutil.which('clang'), 'clang not on PATH')
class NativeDumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        plan_table_check.build_dump()
        cls.text = plan_table_check.run_dump(plan_table_check.DUMP_BINARY, FIRST, LAST,
                                             plan_table_check.DUMP_OUTPUT.with_name('plan_tables_test.txt'))

    def compare(self, text):
        return plan_table_check.compare_dump(text, FIRST, LAST)

    def test_the_c_tables_match(self):
        comparison = self.compare(self.text)
        self.assertEqual(comparison.mismatches, [])
        self.assertEqual(comparison.bit_lengths, LAST - FIRST + 1)
        self.assertGreater(comparison.fields, 10000)

    def test_one_corrupted_set_mask_is_caught(self):
        comparison = self.compare(corrupt(self.text, 'child', 'set', flip_low_bit))
        self.assertEqual(len(comparison.mismatches), 1, comparison.mismatches)
        self.assertIn('set', comparison.mismatches[0])

    def test_other_corruptions_are_caught(self):
        for kind, field, transform in (('orbit', 'mask', flip_low_bit), ('orbit', 'level', lambda value: '9'),
                                       ('plan', 'root_lo', flip_low_bit), ('plan', 'root_hi', flip_low_bit),
                                       ('level', 'threshold', lambda value: str(int(value) + 1)),
                                       ('level', 'width_digits', lambda value: str(int(value) + 1)),
                                       ('level', 'viable', lambda value: str(int(value) * 2)),
                                       ('child', 'clear', flip_low_bit), ('child', 'digit', lambda value: '15'),
                                       ('child', 'first_set', lambda value: str(int(value) + 2)),
                                       ('child', 'add11', lambda value: str((int(value) + 1) % 11))):
            with self.subTest(kind=kind, field=field):
                self.assertTrue(self.compare(corrupt(self.text, kind, field, transform)).mismatches)

    def test_a_missing_child_line_is_caught(self):
        lines = self.text.splitlines()
        first_child = next(index for index, line in enumerate(lines) if line.startswith('child '))
        del lines[first_child]
        self.assertTrue(self.compare('\n'.join(lines)).mismatches)


class ExpectedValueTests(unittest.TestCase):
    def test_level_zero_sets_include_the_forced_one_orbit(self):
        children = plan_table_check.expected_children(9, 0, plan_table_check.orbits.free_orbits(9),
                                                      plan_table_check.enumeration_tree.build_tree(9).forced, [])
        forced = plan_table_check.enumeration_tree.build_tree(9).forced
        self.assertTrue(all(set_mask & forced == forced for _, set_mask, _, _ in children))
        self.assertTrue(all(first_set & forced == 0 for _, _, _, first_set in children))

    def test_missing_plan_line_is_a_mismatch(self):
        comparison = plan_table_check.compare_dump('', 5, 6)
        self.assertEqual(len(comparison.mismatches), 2)


if __name__ == '__main__':
    unittest.main()
