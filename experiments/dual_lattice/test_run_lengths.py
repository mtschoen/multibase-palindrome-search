"""Tests for run_lengths: completion records, shard merging and the speed benchmark.

The search engine is MuditAtrey's (https://github.com/MuditAtrey/palindromes-2-10-16, MIT); these tests use a
fake binary and fake timers, never the real engine, and never assert on wall-clock time.
"""

import hashlib
import json
import pathlib
import shutil
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from experiments.dual_lattice import plan_audit, run_lengths

CERTIFIED_TAIL = ' frontier_depth=3 frontier_total=40 certified=1'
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
        print('length B=%d nodes=%d prunes=%d leaves=%d hits=%s complete=%d cut=12'
              ' frontier_depth=3 frontier_total=40 certified=1%s'
              % (bits, 10 + position, 5, 2, hits, done, suffix))
    sys.exit(1 if mode == 'killed' else 0)
''')


class FakeIdentity:
    def __call__(self, binary_path, plan_directory, bit_lengths):
        return {'git_commit': 'abc123', 'binary_sha256': 'bin', 'plan_source': 'plans', 'plan_sha256': {}}


def plan_text(bit_length, hex_length=3):
    """A minimal valid plan: a length where no dual certificate is built is the header followed by `end`."""
    return ('bits %d\nhex_length %d\ndepth_max %d\nreference_sha synthetic\nflint_version synthetic\nend\n'
            % (bit_length, hex_length, (hex_length + 1) // 2))


def write_plans(directory, bit_lengths=range(9, 13)):
    directory.mkdir(parents=True, exist_ok=True)
    for bits in bit_lengths:
        (directory / ('%d.plan' % bits)).write_text(plan_text(bits), newline='\n')


def plan_hash(directory, bits):
    return hashlib.sha256((directory / ('%d.plan' % bits)).read_bytes()).hexdigest()


def fixed(command):
    """A command builder that ignores the private plan directory (the fake processes do not read plans)."""
    return lambda plan_directory: command


def record(bit_length, shard, total, nodes=10, cut=12, hits=(), plan='h', frontier=(3, 40)):
    verified = {'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'abc123'}
    return {'frontier_depth': frontier[0], 'frontier_total': frontier[1],
            'verified_plan_sha256': {str(bit_length): plan}, 'plan_sha256': {str(bit_length): plan},
            'plan_verified': verified, 'hex_length': (bit_length + 3) // 4, 'bit_length': bit_length,
            'shard': shard, 'shard_total': total,
            'nodes': nodes, 'prunes': 1, 'leaves': 0, 'hits': [str(hit) for hit in hits], 'cut': cut}


class RunTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.script = self.directory / 'fake.py'
        self.script.write_text(FAKE_BINARY)
        self.completions = self.directory / 'completions.jsonl'
        self.plans = self.directory / 'plans'
        write_plans(self.plans)

    def run_mode(self, mode, shard=None):
        command = [sys.executable, '-B', str(self.script), mode] + (['--shard', '%d/%d' % shard] if shard else [])
        return run_lengths.run_hex_length(
            fixed(command), 3, shard, self.directory / 'plans', self.completions, self.directory / 'raw.txt',
            identity=FakeIdentity(), binary_path=self.script)

    def lines(self):
        return self.completions.read_text().splitlines() if self.completions.exists() else []

    def test_killed_run_writes_no_record(self):
        with self.assertRaises(run_lengths.RunError):
            self.run_mode('killed')
        self.assertEqual(self.lines(), [])

    def test_exit_zero_with_missing_length_writes_no_record(self):
        # a truncated exit-0 output: hex 3 covers bit lengths 9..12, only two printed
        command = [sys.executable, '-B', '-c',
                   'print("length B=9 nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12%s")' % CERTIFIED_TAIL]
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(fixed(command), 3, None, self.directory / 'plans', self.completions,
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
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12"
                      " frontier_depth=3 frontier_total=40 certified=1 shard=0/3" % bits)
            ''')]
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(fixed(command), 3, (1, 3), self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_sharded_run_requires_shard_field(self):
        command = [sys.executable, '-B', '-c', textwrap.dedent('''
            for bits in range(9, 13):
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12"
                      " frontier_depth=3 frontier_total=40 certified=1" % bits)
            ''')]
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(fixed(command), 3, (1, 3), self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_malformed_length_line_is_a_run_error(self):
        command = [sys.executable, '-B', '-c', 'print("length B=9 nodes=oops")']
        with self.assertRaises(run_lengths.RunError):
            run_lengths.run_hex_length(fixed(command), 3, None, self.directory / 'plans', self.completions,
                                       self.directory / 'raw.txt', identity=FakeIdentity(), binary_path=self.script)

    def run_command(self, command):
        return run_lengths.run_hex_length(fixed(command), 3, None, self.plans, self.completions,
                                          self.directory / 'raw.txt',
                                          identity=FakeIdentity(), binary_path=self.script)

    def test_tampered_plan_is_rejected_before_any_search(self):
        (self.plans / '10.plan').write_text(plan_text(10, hex_length=4), newline='\n')
        with self.assertRaisesRegex(run_lengths.RunError, 'B=10.*verification'):
            self.run_mode('complete')
        self.assertEqual(self.lines(), [])
        self.assertFalse((self.directory / 'raw.txt').exists())   # the search never started

    def test_missing_plan_is_rejected_before_any_search(self):
        (self.plans / '11.plan').unlink()
        with self.assertRaisesRegex(run_lengths.RunError, 'B=11.*missing'):
            self.run_mode('complete')
        self.assertEqual(self.lines(), [])
        self.assertFalse((self.directory / 'raw.txt').exists())

    def test_plan_for_another_bit_length_is_rejected(self):
        (self.plans / '12.plan').write_text(plan_text(11), newline='\n')
        with self.assertRaisesRegex(run_lengths.RunError, 'B=12.*describes bit length 11'):
            self.run_mode('complete')
        self.assertEqual(self.lines(), [])

    def test_good_plans_give_records_naming_the_verified_hash(self):
        written = self.run_mode('complete')
        for entry in written:
            bits = entry['bit_length']
            self.assertEqual(entry['verified_plan_sha256'], {str(bits): plan_hash(self.plans, bits)} | {
                str(other): plan_hash(self.plans, other) for other in range(9, 13)})
            self.assertEqual(entry['plan_verified']['git_commit'], 'abc123')
            self.assertEqual(entry['plan_verified']['verifier'], plan_audit.VERIFIER_NAME)
            self.assertEqual(entry['plan_verified']['levels_checked'][str(bits)], 0)
            self.assertEqual(entry['plan_sha256'], entry['verified_plan_sha256'])
        self.assertEqual([json.loads(line) for line in self.lines()], written)

    def test_private_copy_changed_during_the_run_is_rejected(self):
        script = textwrap.dedent('''
            import sys
            with open(sys.argv[1] + '/10.plan', 'a') as plan:
                plan.write('window 1 1 1\\n')
            for bits in range(9, 13):
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12"
                      " frontier_depth=3 frontier_total=40 certified=1" % bits)
            ''')
        builder = lambda plan_directory: [sys.executable, '-B', '-c', script, str(plan_directory)]
        with self.assertRaisesRegex(run_lengths.RunError, 'B=10.*changed after verification'):
            run_lengths.run_hex_length(builder, 3, None, self.plans, self.completions, self.directory / 'raw.txt',
                                       identity=FakeIdentity(), binary_path=self.script)
        self.assertEqual(self.lines(), [])

    def test_search_reads_a_private_copy_of_the_verified_bytes(self):
        seen = {}

        def builder(plan_directory):
            seen['directory'] = pathlib.Path(plan_directory)
            seen['bytes'] = {bits: (seen['directory'] / ('%d.plan' % bits)).read_bytes() for bits in range(9, 13)}
            return [sys.executable, '-B', str(self.script), 'complete']

        shared_bytes = {bits: (self.plans / ('%d.plan' % bits)).read_bytes() for bits in range(9, 13)}
        run_lengths.run_hex_length(builder, 3, None, self.plans, self.completions, self.directory / 'raw.txt',
                                   identity=FakeIdentity(), binary_path=self.script)
        self.assertNotEqual(seen['directory'], self.plans)
        self.assertEqual(seen['bytes'], shared_bytes)

    def test_swapping_the_shared_plan_during_the_run_cannot_matter(self):
        original = plan_hash(self.plans, 10)
        script = textwrap.dedent('''
            import sys
            with open(sys.argv[1], 'a') as plan:
                plan.write('garbage\\n')
            for bits in range(9, 13):
                print("length B=%d nodes=1 prunes=1 leaves=0 hits= complete=1 cut=12"
                      " frontier_depth=3 frontier_total=40 certified=1" % bits)
            ''')
        builder = lambda plan_directory: [sys.executable, '-B', '-c', script, str(self.plans / '10.plan')]
        written = run_lengths.run_hex_length(builder, 3, None, self.plans, self.completions,
                                             self.directory / 'raw.txt', identity=FakeIdentity(),
                                             binary_path=self.script)
        self.assertEqual(written[1]['verified_plan_sha256']['10'], original)

    def test_unchanged_plans_pass_the_after_run_check(self):
        self.assertEqual(len(self.run_mode('complete')), 4)

    def test_command_run_verifies_a_cached_plan(self):
        (self.plans / '9.plan').write_text('bits 9\n', newline='\n')   # truncated cached plan
        fake = [sys.executable, '-B', str(self.script), 'complete']
        patches = (mock.patch.object(run_lengths, 'COMPLETIONS_PATH', self.completions),
                   mock.patch.object(run_lengths, 'RAW_DIRECTORY', self.directory / 'raw'),
                   mock.patch.object(run_lengths, 'GPU_BINARY', self.script),
                   mock.patch.object(run_lengths, 'run_identity', FakeIdentity()),
                   mock.patch.object(run_lengths, 'gpu_command', lambda *arguments, **keywords: fake))
        arguments = run_lengths.build_parser().parse_args(
            ['run', '--hex-from', '3', '--hex-to', '3', '--plan-dir', str(self.plans)])
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            self.assertEqual(run_lengths.command_run(arguments), 1)
            self.assertEqual(self.lines(), [])
            write_plans(self.plans)
            self.assertEqual(run_lengths.command_run(arguments), 0)
            self.assertEqual(len(self.lines()), 4)

    def test_gpu_command_has_certified_flags(self):
        command = run_lengths.gpu_command(pathlib.Path('tripal_dual_cuda'), 100, (1, 4), pathlib.Path('plans'), 1, 12)
        self.assertEqual(command[1:3], ['100', '100'])
        for flag, value in (('--plan-dir', 'plans'), ('--device', '1'), ('--shard', '1/4'), ('--cut', '12')):
            self.assertEqual(command[command.index(flag) + 1], value)


class BenchVerificationTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.plans = self.directory / 'plans'
        write_plans(self.plans)
        self.arguments = run_lengths.build_parser().parse_args(
            ['bench', '--hex', '3', '--plan-dir', str(self.plans)])

    def test_tampered_plan_stops_bench_before_any_timed_run(self):
        (self.plans / '10.plan').write_text('bits 10\n', newline='\n')
        with mock.patch.object(run_lengths, 'timed_gpu') as gpu, mock.patch.object(run_lengths, 'timed_reference') \
                as reference:
            self.assertEqual(run_lengths.command_bench(self.arguments), 1)
        gpu.assert_not_called()
        reference.assert_not_called()

    def test_bench_searches_a_private_copy_of_verified_plans(self):
        seen = []

        def fake_gpu(hex_length, plan_directory, device, timeout, sieve=True):
            seen.append(sorted(path.name for path in pathlib.Path(plan_directory).glob('*.plan')))
            self.assertNotEqual(pathlib.Path(plan_directory), self.plans)
            return {}, 1.0

        def fake_bench(hex_length, reference, gpu, *rest):
            gpu()
            raise run_lengths.BenchError('stop after the gpu side')

        with mock.patch.object(run_lengths, 'timed_gpu', fake_gpu), mock.patch.object(
                run_lengths, 'bench_hex', fake_bench):
            self.assertEqual(run_lengths.command_bench(self.arguments), 1)
        self.assertEqual(seen, [['10.plan', '11.plan', '12.plan', '9.plan']])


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

    def test_in_run_record_needs_the_marker_and_consistent_hashes(self):
        no_marker = {key: value for key, value in record(400, 0, 1).items() if key != 'plan_verified'}
        with self.assertRaisesRegex(run_lengths.MergeError, 'plan_verified'):
            run_lengths.merge_records([no_marker])
        diverged = {**record(400, 0, 1), 'plan_sha256': {'400': 'other'}}
        with self.assertRaisesRegex(run_lengths.MergeError, 'differs from plan_sha256'):
            run_lengths.merge_records([diverged])

    def test_merged_length_states_the_kind_of_verification(self):
        legacy = {key: value for key, value in record(401, 0, 1).items()
                  if key not in ('verified_plan_sha256', 'plan_verified')}
        legacy['plan_sha256'] = {'401': 'p'}
        audit = {'record_type': 'plan_audit', 'bit_length': 401, 'verified': True, 'verified_plan_sha256': 'p',
                 'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'audit-commit'}
        merged = run_lengths.merge_records([record(400, 0, 1), legacy], [audit])
        self.assertEqual(merged[400].verification, 'in-run')
        self.assertEqual(merged[400].verifier_commits, ['abc123'])
        self.assertEqual(merged[401].verification, 'legacy-audit')
        self.assertEqual(merged[401].verifier_commits, ['audit-commit'])

    def test_audit_without_the_verifier_identity_is_not_accepted(self):
        legacy = {key: value for key, value in record(400, 0, 1).items()
                  if key not in ('verified_plan_sha256', 'plan_verified')}
        legacy['plan_sha256'] = {'400': 'p'}
        audit = {'record_type': 'plan_audit', 'bit_length': 400, 'verified': True, 'verified_plan_sha256': 'p',
                 'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'c'}
        for broken in ({**audit, 'verifier': 'other'}, {**audit, 'git_commit': None},
                       {key: value for key, value in audit.items() if key != 'verifier'}):
            with self.subTest(audit=broken), self.assertRaisesRegex(run_lengths.MergeError, 'no verified plan hash'):
                run_lengths.merge_records([legacy], [broken])

    def test_record_without_a_verified_plan_hash_is_refused(self):
        bare = {key: value for key, value in record(400, 0, 1).items() if key != 'verified_plan_sha256'}
        with self.assertRaisesRegex(run_lengths.MergeError, 'no verified plan hash'):
            run_lengths.merge_records([bare])
        with self.assertRaisesRegex(run_lengths.MergeError, 'no verified plan hash'):
            run_lengths.merge_records([{**record(400, 0, 1), 'verified_plan_sha256': {}}])

    def test_shards_with_differing_plan_hashes_are_refused(self):
        with self.assertRaisesRegex(run_lengths.MergeError, 'different plans'):
            run_lengths.merge_records([record(400, 0, 2, plan='a'), record(400, 1, 2, plan='b')])

    def test_runs_with_different_shard_totals_but_differing_plan_hashes_are_refused(self):
        with self.assertRaisesRegex(run_lengths.MergeError, 'different plans'):
            run_lengths.merge_records([record(400, 0, 1, plan='a'), record(400, 0, 2, plan='b'),
                                       record(400, 1, 2, plan='b')])

    def test_legacy_record_is_accepted_when_an_audit_verified_the_same_plan(self):
        legacy = {key: value for key, value in record(400, 0, 1).items()
                  if key not in ('verified_plan_sha256', 'plan_verified')}
        legacy['plan_sha256'] = {'400': 'p'}
        audit = {'record_type': 'plan_audit', 'bit_length': 400, 'verified': True, 'verified_plan_sha256': 'p',
                 'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'c'}
        self.assertTrue(run_lengths.merge_records([legacy], [audit])[400].complete)
        for bad in ({**audit, 'verified_plan_sha256': 'q'}, {**audit, 'verified': False, 'verified_plan_sha256': None}):
            with self.subTest(audit=bad), self.assertRaisesRegex(run_lengths.MergeError, 'no verified plan hash'):
                run_lengths.merge_records([legacy], [bad])


class AuditPlansTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.plans = self.directory / 'plans'
        write_plans(self.plans)
        self.completions = self.directory / 'completions.jsonl'
        self.completions.write_text(json.dumps(record(9, 0, 1)) + '\n')
        self.audits = self.directory / 'plan_audits.jsonl'

    def audit(self):
        arguments = run_lengths.build_parser().parse_args(
            ['audit-plans', '--hex-from', '3', '--hex-to', '3', '--plan-dir', str(self.plans),
             '--audits', str(self.audits)])
        with mock.patch.object(run_lengths, 'git_identity', lambda: 'abc123'):
            return run_lengths.command_audit_plans(arguments)

    def stored(self):
        return [json.loads(line) for line in self.audits.read_text().splitlines()]

    def test_audit_records_hash_and_outcome_without_touching_completions(self):
        before = self.completions.read_bytes()
        self.assertEqual(self.audit(), 0)
        self.assertEqual(self.completions.read_bytes(), before)
        stored = self.stored()
        self.assertEqual([entry['bit_length'] for entry in stored], [9, 10, 11, 12])
        for entry in stored:
            self.assertTrue(entry['verified'])
            self.assertEqual(entry['verified_plan_sha256'], plan_hash(self.plans, entry['bit_length']))
            self.assertEqual((entry['record_type'], entry['git_commit']), ('plan_audit', 'abc123'))

    def test_audit_records_a_failing_plan_and_exits_non_zero(self):
        (self.plans / '11.plan').write_text('bits 11\n', newline='\n')
        self.assertEqual(self.audit(), 1)
        by_bits = {entry['bit_length']: entry for entry in self.stored()}
        self.assertFalse(by_bits[11]['verified'])
        self.assertIsNone(by_bits[11]['verified_plan_sha256'])
        self.assertTrue(by_bits[10]['verified'])

    def test_merge_command_uses_the_sidecar_audits(self):
        legacy = {key: value for key, value in record(9, 0, 1).items()
                  if key not in ('verified_plan_sha256', 'plan_verified')}
        legacy['plan_sha256'] = {'9': plan_hash(self.plans, 9)}
        self.completions.write_text(json.dumps(legacy) + '\n')
        arguments = run_lengths.build_parser().parse_args(
            ['merge', '--completions', str(self.completions), '--audits', str(self.audits)])
        self.assertEqual(run_lengths.command_merge(arguments), 1)   # no audit yet: refused
        self.audit()
        with mock.patch('builtins.print') as printed:
            self.assertEqual(run_lengths.command_merge(arguments), 0)
        self.assertIn('verification=legacy-audit', ' '.join(str(call.args[0]) for call in printed.call_args_list))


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
