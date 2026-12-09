"""Tests for run_lengths: completion records, shard merging and the speed benchmark.

The search engine is MuditAtrey's (https://github.com/MuditAtrey/palindromes-2-10-16, MIT); these tests use a
fake binary and fake timers, never the real engine, and never assert on wall-clock time.
"""

import json
import pathlib
import shutil
import sys
import tempfile
import textwrap
import unittest

from experiments.dual_lattice import run_lengths

FAKE_BINARY = textwrap.dedent('''
    import sys
    mode = sys.argv[1]
    hex_length = 3
    shard = None
    if '--shard' in sys.argv:
        shard = sys.argv[sys.argv.index('--shard') + 1]
    bit_lengths = range(4 * hex_length - 3, 4 * hex_length + 1)
    if mode == 'incomplete':
        bit_lengths = list(bit_lengths)
    for position, bits in enumerate(bit_lengths):
        done = 0 if (mode == 'incomplete' and position == 3) else 1
        hits = '5,7' if position == 0 else ''
        suffix = ' shard=%s' % shard if shard else ''
        print('length B=%d nodes=%d prunes=%d leaves=%d hits=%s complete=%d cut=12%s'
              % (bits, 10 + position, 5, 2, hits, done, suffix))
    sys.exit(1 if mode == 'killed' else 0)
''')


class FakeIdentity:
    def __call__(self, binary_path, plan_directory, bit_lengths):
        return {'git_commit': 'abc123', 'binary_sha256': 'bin', 'plan_source': 'plans', 'plan_sha256': {}}


def record(bit_length, shard, total, nodes=10, cut=12, hits=()):
    return {'hex_length': (bit_length + 3) // 4, 'bit_length': bit_length, 'shard': shard, 'shard_total': total,
            'nodes': nodes, 'prunes': 1, 'leaves': 0, 'hits': [str(hit) for hit in hits], 'cut': cut}


class RunTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.script = self.directory / 'fake.py'
        self.script.write_text(FAKE_BINARY)
        self.completions = self.directory / 'completions.jsonl'

    def run_mode(self, mode, shard=None):
        command = [sys.executable, '-B', str(self.script), mode] + (['--shard', '%d/%d' % shard] if shard else [])
        return run_lengths.run_hex_length(
            command, 3, shard, self.directory / 'plans', self.completions, self.directory / 'raw.txt',
            identity=FakeIdentity(), binary_path=self.script)

    def lines(self):
        return self.completions.read_text().splitlines() if self.completions.exists() else []

    def test_killed_run_writes_no_record(self):
        with self.assertRaises(run_lengths.RunError):
            self.run_mode('killed')
        self.assertEqual(self.lines(), [])

    def test_exit_zero_with_missing_length_writes_no_record(self):
        # a truncated exit-0 output: hex 3 covers bit lengths 9..12, only two printed
        command = [sys.executable, '-B', '-c', 'print("length B=9 nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12")']
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(command, 3, None, self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_incomplete_length_writes_no_record(self):
        with self.assertRaises(run_lengths.RunError):
            self.run_mode('incomplete')
        self.assertEqual(self.lines(), [])

    def test_complete_run_writes_one_record_per_bit_length(self):
        written = self.run_mode('complete', shard=(1, 3))
        self.assertEqual([entry['bit_length'] for entry in written], [9, 10, 11, 12])
        stored = [json.loads(line) for line in self.lines()]
        self.assertEqual(stored, written)
        first = stored[0]
        self.assertEqual((first['shard'], first['shard_total'], first['cut'], first['hits']), (1, 3, 12, ['5', '7']))
        self.assertEqual((first['git_commit'], first['binary_sha256']), ('abc123', 'bin'))

    def test_shard_mismatch_in_output_is_rejected(self):
        command = [sys.executable, '-B', '-c', textwrap.dedent('''
            for bits in range(9, 13):
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12 shard=0/3" % bits)
            ''')]
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(command, 3, (1, 3), self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_sharded_run_requires_shard_field(self):
        command = [sys.executable, '-B', '-c', textwrap.dedent('''
            for bits in range(9, 13):
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12" % bits)
            ''')]
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(command, 3, (1, 3), self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_malformed_length_line_is_a_run_error(self):
        command = [sys.executable, '-B', '-c', 'print("length B=9 nodes=oops")']
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(command, 3, None, self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)

    def test_gpu_command_has_certified_flags(self):
        command = run_lengths.gpu_command(pathlib.Path('tripal_dual_cuda'), 100, (1, 4), pathlib.Path('plans'), 1, 12)
        self.assertEqual(command[1:3], ['100', '100'])
        for flag, value in (('--plan-dir', 'plans'), ('--device', '1'), ('--shard', '1/4'), ('--cut', '12')):
            self.assertEqual(command[command.index(flag) + 1], value)


class MergeTests(unittest.TestCase):
    def test_missing_shard_not_complete(self):
        report = run_lengths.merge_records([record(400, 0, 3), record(400, 2, 3)])
        self.assertFalse(report[400].complete)
        self.assertEqual(report[400].missing_shards, [1])

    def test_all_shards_complete_and_sums_hits(self):
        report = run_lengths.merge_records([record(400, shard, 3, nodes=7, hits=[shard]) for shard in range(3)])
        self.assertTrue(report[400].complete)
        self.assertEqual((report[400].nodes, report[400].hits), (21, [0, 1, 2]))

    def test_sum_exceeds_64_bits(self):
        report = run_lengths.merge_records([record(400, 0, 2, nodes=2 ** 63), record(400, 1, 2, nodes=2 ** 63)])
        self.assertEqual(report[400].nodes, 2 ** 64)
        # the same counts survive a JSON round trip
        text = '\n'.join(json.dumps(record(400, shard, 2, nodes=2 ** 63)) for shard in range(2))
        again = run_lengths.merge_records(run_lengths.read_records_text(text))
        self.assertEqual(again[400].nodes, 2 ** 64)

    def test_duplicate_shard_detected(self):
        with self.assertRaises(run_lengths.MergeError):
            run_lengths.merge_records([record(400, 0, 2, nodes=5), record(400, 0, 2, nodes=6)])

    def test_identical_duplicate_counts_once(self):
        report = run_lengths.merge_records([record(400, 0, 1, nodes=5), record(400, 0, 1, nodes=5)])
        self.assertEqual(report[400].nodes, 5)

    def test_provenance_disagreement_is_an_error(self):
        for field, other in (('binary_sha256', 'b'), ('git_commit', 'c2'), ('plan_sha256', {'400': 'p2'})):
            with self.subTest(field=field):
                first = {**record(400, 0, 2), 'binary_sha256': 'a', 'git_commit': 'c1', 'plan_sha256': {'400': 'p1'}}
                second = {**first, 'shard': 1, field: other}
                with self.assertRaises(run_lengths.MergeError):
                    run_lengths.merge_records([first, second])

    def test_identical_counts_from_a_different_binary_is_an_error(self):
        first = {**record(400, 0, 1), 'binary_sha256': 'a'}
        with self.assertRaises(run_lengths.MergeError):
            run_lengths.merge_records([first, {**first, 'binary_sha256': 'b'}])

    def test_shard_index_out_of_range_is_an_error(self):
        with self.assertRaises(run_lengths.MergeError):
            run_lengths.merge_records([record(400, 3, 3)])

    def test_cut_disagreement_is_an_error(self):
        with self.assertRaises(run_lengths.MergeError):
            run_lengths.merge_records([record(400, 0, 2, cut=12), record(400, 1, 2, cut=20)])

    def test_unsharded_record_is_complete(self):
        self.assertTrue(run_lengths.merge_records([record(9, 0, 1)])[9].complete)


class BenchTests(unittest.TestCase):
    def lengths(self, nodes_scale=1):
        return {bits: run_lengths.LengthCounts(bits, 10 * nodes_scale, 5, 0, (), True) for bits in range(397, 401)}

    def test_speedup_and_equal_counts(self):
        timings = iter([(self.lengths(), 20.0), (self.lengths(), 4.0)])
        result = run_lengths.bench_hex(100, reference=lambda: next(timings), gpu=lambda: next(timings))
        self.assertEqual((result.reference_seconds, result.gpu_seconds, result.speedup), (20.0, 4.0, 5.0))
        self.assertTrue(result.counts_equal)
        self.assertEqual(result.compared_bit_lengths, [397, 398, 399, 400])

    def test_count_mismatch_is_an_error_not_a_speedup(self):
        with self.assertRaises(run_lengths.BenchError):
            run_lengths.bench_hex(100, reference=lambda: (self.lengths(), 20.0),
                                  gpu=lambda: (self.lengths(nodes_scale=2), 4.0))

    def test_sieve_difference_is_settled_by_a_sieve_off_comparison(self):
        gpu = self.lengths()
        gpu[397] = run_lengths.LengthCounts(397, 999, 5, 0, (), True)
        result = run_lengths.bench_hex(
            100, reference=lambda: (self.lengths(), 20.0), gpu=lambda: (gpu, 4.0),
            reference_no_sieve=lambda: (self.lengths(), 0.0), gpu_no_sieve=lambda: (self.lengths(), 0.0),
            comparable=lambda bits: bits != 397)
        self.assertEqual(result.sieve_off_bit_lengths, [397])
        self.assertEqual(result.compared_bit_lengths, [397, 398, 399, 400])

    def test_sieve_off_mismatch_is_an_error(self):
        gpu = self.lengths()
        gpu[397] = run_lengths.LengthCounts(397, 999, 5, 0, (), True)
        with self.assertRaises(run_lengths.BenchError):
            run_lengths.bench_hex(
                100, reference=lambda: (self.lengths(), 20.0), gpu=lambda: (gpu, 4.0),
                reference_no_sieve=lambda: (self.lengths(), 0.0), gpu_no_sieve=lambda: (gpu, 0.0),
                comparable=lambda bits: bits != 397)

    def test_difference_at_a_comparable_length_is_an_error_even_with_sieve_off_runs(self):
        gpu = self.lengths()
        gpu[400] = run_lengths.LengthCounts(400, 999, 5, 0, (), True)
        with self.assertRaises(run_lengths.BenchError):
            run_lengths.bench_hex(
                100, reference=lambda: (self.lengths(), 20.0), gpu=lambda: (gpu, 4.0),
                reference_no_sieve=lambda: (self.lengths(), 0.0), gpu_no_sieve=lambda: (self.lengths(), 0.0),
                comparable=lambda bits: bits != 397)

    def test_incomplete_gpu_length_is_an_error(self):
        gpu = self.lengths()
        gpu[400] = run_lengths.LengthCounts(400, 10, 5, 0, (), False)
        with self.assertRaises(run_lengths.BenchError):
            run_lengths.bench_hex(100, reference=lambda: (self.lengths(), 1.0), gpu=lambda: (gpu, 1.0))

    def test_sieve_comparability_matches_power_of_ten_rule(self):
        self.assertTrue(run_lengths.sieve_comparable(400))
        self.assertFalse(run_lengths.sieve_comparable(399))   # 10^120 lies in [2^398, 2^399)
        self.assertFalse(run_lengths.sieve_comparable(4))     # 10 lies in [8, 16)


if __name__ == '__main__':
    unittest.main()
