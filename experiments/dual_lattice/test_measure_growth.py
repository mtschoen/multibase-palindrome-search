"""Tests for the growth measurement runner; they never invoke WSL or the binary."""

import pathlib
import unittest

from experiments.dual_lattice import measure_growth as growth

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'


def read_fixture(name):
    return (FIXTURES / name).read_text(encoding='utf-8')


class ParseTests(unittest.TestCase):
    def test_parse_complete_fixture(self):
        records = growth.parse_hexdfs_output(read_fixture('hexdfs_40_41.out'))
        self.assertGreaterEqual(len(records), 2)
        self.assertEqual([record.bit_length for record in records], list(range(157, 165)))
        for record in records:
            self.assertTrue(record.complete)
            self.assertGreater(record.nodes, 0)
            self.assertEqual(record.hits, [])
        self.assertEqual(records[3].hex_length, 40)
        self.assertEqual(records[3].nodes, 1350)
        self.assertEqual(records[-1].hex_length, 41)

    def test_parse_incomplete_marks_record(self):
        records = growth.parse_hexdfs_output(read_fixture('hexdfs_incomplete.out'))
        self.assertTrue(records[0].complete)
        self.assertFalse(records[-1].complete)

    def test_nonzero_exit_code_marks_all_incomplete(self):
        records = growth.parse_hexdfs_output(read_fixture('hexdfs_40_41.out'), exit_code=1)
        self.assertTrue(records)
        self.assertFalse(any(record.complete for record in records))

    def test_hit_lines_attach_to_next_row(self):
        text = (
            '|  hex |    B |\n'
            'HIT 15\n'
            'HIT 1234567890123456789012345678901234567890\n'
            '|     1|     4|             6|            0|           1|       2|    0.000|\n'
        )
        records = growth.parse_hexdfs_output(text)
        self.assertEqual(records[0].hits, [15, 1234567890123456789012345678901234567890])

    def test_aggregate_by_hex_sums_bit_lengths(self):
        records = growth.parse_hexdfs_output(read_fixture('hexdfs_40_41.out'))
        totals = growth.aggregate_by_hex(records)
        self.assertEqual(totals[40].nodes, 3 + 1 + 2 + 1350)
        self.assertEqual(totals[41].nodes, 5 + 1 + 20170 + 11682)
        self.assertTrue(totals[41].complete)


class FitTests(unittest.TestCase):
    def test_fit_exact_ratio(self):
        fit = growth.fit_growth([(116, 1000), (117, 3000), (118, 9000)])
        self.assertAlmostEqual(fit.ratio_per_hex_digit, 3.0, delta=1e-9)
        self.assertAlmostEqual(fit.low, 3.0, delta=1e-9)
        self.assertAlmostEqual(fit.high, 3.0, delta=1e-9)

    def test_fit_low_high_are_consecutive_extremes(self):
        fit = growth.fit_growth([(1, 100), (2, 200), (3, 800)])
        self.assertAlmostEqual(fit.low, 2.0, delta=1e-9)
        self.assertAlmostEqual(fit.high, 4.0, delta=1e-9)

    def test_project_uses_speedup(self):
        fit = growth.GrowthFit(ratio_per_hex_digit=2.0, low=2.0, high=2.0)
        central, low, high = growth.project_seconds(fit, 118, 100.0, 120, 10.0)
        self.assertAlmostEqual(central, 40.0, delta=1e-9)
        self.assertAlmostEqual(low, 40.0, delta=1e-9)
        self.assertAlmostEqual(high, 40.0, delta=1e-9)

    def test_project_range_spans_low_and_high(self):
        fit = growth.GrowthFit(ratio_per_hex_digit=2.0, low=1.5, high=3.0)
        central, low, high = growth.project_seconds(fit, 118, 100.0, 119, 1.0)
        self.assertAlmostEqual((low, central, high), (150.0, 200.0, 300.0), delta=1e-9)


class PublishedTests(unittest.TestCase):
    def test_published_rows_parse(self):
        text = (
            'hex_digits,bit_lengths,below,nodes,seconds,hits,hit_values,configuration\n'
            '116,461-464,2^464,9000000,100.0,0,,2-adic + dual-lattice certificate (integer-only)\n'
            '117,465-468,2^468,27000000,300.5,0,,2-adic + dual-lattice certificate (integer-only)\n'
            '118,469-472,2^472,52466688904,778.1,0,,2-adic + dual-lattice certificate (integer-only)\n'
        )
        rows = growth.parse_published_rows(text)
        self.assertEqual(rows, [(116, 9000000), (117, 27000000), (118, 52466688904)])


class ShardTests(unittest.TestCase):
    def test_choose_shards_is_seeded_and_distinct(self):
        first = growth.choose_shards(3, 16, seed=7)
        self.assertEqual(first, growth.choose_shards(3, 16, seed=7))
        self.assertEqual(len(set(first)), 3)
        self.assertTrue(all(0 <= shard < 16 for shard in first))

    def test_scale_estimate(self):
        self.assertEqual(growth.scale_estimate(10, 2, 8), 40)


if __name__ == '__main__':
    unittest.main()
