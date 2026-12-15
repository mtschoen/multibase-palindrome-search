"""Tests for the record path of run_lengths: the merge hex-range filter, the in-run verifier name, the timeout, the
certified flag and the frontier that the shards of a sharded group must share.

The search engine is MuditAtrey's (https://github.com/MuditAtrey/palindromes-2-10-16, MIT); these tests use fake
records and a fake command, never the real engine, and never assert on wall-clock time.
"""

import json
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from experiments.dual_lattice import run_lengths
from experiments.dual_lattice.test_run_lengths import FakeIdentity, fixed, record, write_plans

SLEEPING_COMMAND = [sys.executable, '-B', '-c', 'import time; time.sleep(60)']


def smoke_record(bit_length, shard):
    """A record like the hex 100 smoke output: sharded and from before plan verification."""
    entry = record(bit_length, shard, 2)
    del entry['verified_plan_sha256'], entry['plan_verified']
    return entry


class MergeRangeTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.completions = self.directory / 'completions.jsonl'
        entries = [smoke_record(397, 0)] + [record(bits, 0, 1, nodes=bits) for bits in range(9, 17)]
        self.completions.write_text(''.join(json.dumps(entry) + '\n' for entry in entries))

    def merge(self, *bounds):
        arguments = run_lengths.build_parser().parse_args(
            ['merge', '--completions', str(self.completions), '--audits', str(self.directory / 'absent.jsonl'),
             *bounds])
        with mock.patch('builtins.print') as printed:
            status = run_lengths.command_merge(arguments)
        return status, [str(call.args[0]) for call in printed.call_args_list]

    def test_without_a_range_the_smoke_record_is_refused(self):
        status, output = self.merge()
        self.assertEqual(status, 1)
        self.assertIn('no verified plan hash', output[0])

    def test_a_hex_range_merges_only_its_records(self):
        status, output = self.merge('--hex-from', '3', '--hex-to', '3')
        self.assertEqual(status, 0)
        self.assertEqual([line.split()[0] for line in output[:-1]], ['B=9', 'B=10', 'B=11', 'B=12'])
        self.assertEqual(output[-1], 'total nodes over complete bit lengths: %d' % sum(range(9, 13)))

    def test_one_bound_alone_restricts_one_side(self):
        status, output = self.merge('--hex-to', '4')
        self.assertEqual((status, len(output)), (0, 9))
        status, output = self.merge('--hex-from', '4')
        self.assertEqual(status, 1)   # the hex 100 smoke record is still inside the range

    def test_records_are_never_rewritten(self):
        before = self.completions.read_bytes()
        self.merge('--hex-from', '3', '--hex-to', '3')
        self.assertEqual(self.completions.read_bytes(), before)


class InRunVerifierTests(unittest.TestCase):
    def test_in_run_marker_must_name_the_plan_verifier(self):
        entry = record(400, 0, 1)
        entry['plan_verified'] = {**entry['plan_verified'], 'verifier': 'another.verifier'}
        with self.assertRaisesRegex(run_lengths.MergeError, 'plan_verified marker naming the verifier'):
            run_lengths.merge_records([entry])
        self.assertTrue(run_lengths.merge_records([record(400, 0, 1)])[400].complete)


class FrontierMergeTests(unittest.TestCase):
    def test_sharded_records_must_name_one_frontier(self):
        complete = run_lengths.merge_records([record(400, shard, 2) for shard in range(2)])
        self.assertTrue(complete[400].complete)
        with self.assertRaisesRegex(run_lengths.MergeError, 'different frontiers'):
            run_lengths.merge_records([record(400, 0, 2), record(400, 1, 2, frontier=(4, 40))])
        with self.assertRaisesRegex(run_lengths.MergeError, 'different frontiers'):
            run_lengths.merge_records([record(400, 0, 2), record(400, 1, 2, frontier=(3, 41))])
        for missing in ('frontier_depth', 'frontier_total'):
            bare = record(400, 1, 2)
            del bare[missing]
            with self.subTest(missing=missing), self.assertRaisesRegex(run_lengths.MergeError, 'name its frontier'):
                run_lengths.merge_records([record(400, 0, 2), bare])

    def test_unsharded_record_without_a_frontier_still_merges(self):
        legacy = record(400, 0, 1)
        del legacy['frontier_depth'], legacy['frontier_total']
        self.assertTrue(run_lengths.merge_records([legacy])[400].complete)


class CertifiedRunTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.plans = self.directory / 'plans'
        write_plans(self.plans)
        self.completions = self.directory / 'completions.jsonl'

    def run_lines(self, tail):
        line = 'length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12' + tail
        script = 'for bits in range(9, 13): print(%r %% bits)' % line
        return run_lengths.run_hex_length(fixed([sys.executable, '-B', '-c', script]), 3, None, self.plans,
                                          self.completions, self.directory / 'raw.txt', identity=FakeIdentity(),
                                          binary_path=self.directory / 'unused')

    def test_uncertified_or_frontierless_lines_write_no_record(self):
        for tail in ('', ' frontier_depth=3 frontier_total=40 certified=0', ' frontier_depth=3 certified=1',
                     ' frontier_total=40 certified=1'):
            with self.subTest(tail=tail), self.assertRaisesRegex(run_lengths.RunError, 'certified=1'):
                self.run_lines(tail)
            self.assertFalse(self.completions.exists())

    def test_records_keep_the_frontier(self):
        written = self.run_lines(' frontier_depth=7 frontier_total=1234 certified=1')
        self.assertEqual({(entry['frontier_depth'], entry['frontier_total']) for entry in written}, {(7, 1234)})
        stored = [json.loads(line) for line in self.completions.read_text().splitlines()]
        self.assertEqual(stored, written)


class TimeoutTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.plans = self.directory / 'plans'
        write_plans(self.plans)
        self.completions = self.directory / 'completions.jsonl'

    def test_timeout_calls_the_cleanup_and_raises(self):
        cleaned = []
        with self.assertRaisesRegex(run_lengths.RunError, 'timed out'):
            run_lengths.execute(SLEEPING_COMMAND, self.directory / 'raw.txt', 0.5, lambda: cleaned.append(True))
        self.assertEqual(cleaned, [True])

    def test_timed_out_run_writes_no_record(self):
        with self.assertRaisesRegex(run_lengths.RunError, 'timed out'):
            run_lengths.run_hex_length(fixed(SLEEPING_COMMAND), 3, None, self.plans, self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(),
                                       binary_path=self.directory / 'unused', timeout=0.5)
        self.assertFalse(self.completions.exists())


if __name__ == '__main__':
    unittest.main()
