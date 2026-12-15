"""Tests for audit_tieout on synthetic records only: no binary, GPU or audit run is involved.

The audited search is MuditAtrey's (https://github.com/MuditAtrey/palindromes-2-10-16, MIT).
"""

import copy
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from experiments.dual_lattice import audit_tieout, plan_audit

HEX = 3
BITS = [9, 10, 11, 12]
SOURCE = 'source-a'
BINARY = 'binary-of-record'
PRODUCTION_RAW = 'raw/hex3_production_gpu.out'
RATES = ','.join('%d:%d' % (depth, 0 if depth <= 8 else 20) for depth in range(1, 65))


def plan_of(bits):
    return 'plan-%d' % bits


def completion(bits, legacy=False, nodes=None):
    entry = {'hex_length': HEX, 'bit_length': bits, 'shard': 0, 'shard_total': 1, 'nodes': nodes or 100 + bits,
             'prunes': 50, 'leaves': 0, 'hits': [], 'cut': 12, 'git_commit': 'commit', 'binary_sha256': BINARY,
             'plan_sha256': {str(bits): plan_of(bits)}}
    if not legacy:
        entry['verified_plan_sha256'] = {str(bits): plan_of(bits)}
        entry['plan_verified'] = {'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'commit'}
    return entry


def plan_audit_record(bits):
    return {'record_type': 'plan_audit', 'hex_length': HEX, 'bit_length': bits, 'verified': True,
            'verified_plan_sha256': plan_of(bits), 'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'later'}


def common(record_type):
    return {'record_type': record_type, 'hex_length': HEX, 'bit_lengths': list(BITS), 'negative_control': False,
            'verified_plan_sha256': {str(bits): plan_of(bits) for bits in BITS},
            'plan_verified': {'verifier': plan_audit.VERIFIER_NAME, 'git_commit': 'audit'},
            'failures': [], 'outcome': 'pass'}


def build(source=SOURCE, fault=0):
    return {'source': source, 'fault': fault, 'working_tree_source': source}


def enumeration_record(source=SOURCE):
    record = common('enumeration_audit')
    record.update({'binaries': {'production_gpu': {'sha256': BINARY}}, 'build_identity': {'gpu': build(source)},
                   'configurations': [{'name': 'production_gpu', 'arguments': [], 'raw_output': PRODUCTION_RAW}]})
    return record


def oracle_record(source=SOURCE, justified=(7, 5)):
    record = common('oracle_sample_audit')
    record['build_identity'] = build(source)
    record['runs'] = [{'source': 'gpu', 'outcome': 'pass', 'convert_exit': 0, 'check_exit': 0,
                       'completeness_problems': [], 'complete': list(BITS), 'counts': {'justified': count},
                       'native_dump': {'identity': {'build': {'source': source, 'fault': '0'},
                                                    'sample_config': {'rates': RATES}}}}
                      for count in justified]
    return record


def length_lines(nodes_override=None, complete=1):
    lines = []
    for bits in BITS:
        nodes = (nodes_override or {}).get(bits, 100 + bits)
        lines.append('length B=%d nodes=%d prunes=50 leaves=0 hits= complete=%d cut=12' % (bits, nodes, complete))
        lines.append('frontier B=%d depth=3 subtrees=0 launches=0 overflow_reruns=0' % bits)
    return '\n'.join(lines) + '\n'


class TieOutTests(unittest.TestCase):
    def setUp(self):
        self.completions = [completion(bits) for bits in BITS]
        self.plan_audits = []
        self.audits = [(1, enumeration_record()), (2, oracle_record())]
        self.raw = {PRODUCTION_RAW: length_lines()}
        self.binary = BINARY

    def tie_out(self):
        def read(relative):
            if relative not in self.raw:
                raise OSError('no such file %s' % relative)
            return self.raw[relative]
        return audit_tieout.tie_out_hex(HEX, self.completions, self.plan_audits, self.audits, read, self.binary)

    def assertGap(self, pattern):
        result = self.tie_out()
        self.assertTrue(result.gaps, 'expected a gap matching %r' % pattern)
        self.assertRegex(' | '.join(result.gaps), pattern)

    def test_consistent_records_tie_out(self):
        result = self.tie_out()
        self.assertEqual(result.gaps, [])
        self.assertEqual((result.enumeration_line, result.oracle_line), (1, 2))
        self.assertEqual(result.sampled_prunes, 12)
        self.assertEqual(result.sample_exponents, [(1, 8, 0), (9, 64, 20)])
        self.assertEqual((result.verification, result.length_lines_equal, result.source), ('in-run', 4, SOURCE))
        self.assertIn('tie-out pass', audit_tieout.describe(result))

    def test_legacy_records_need_the_plan_audit_sidecar(self):
        self.completions = [completion(bits, legacy=True) for bits in BITS]
        self.assertGap('do not merge')
        self.plan_audits = [plan_audit_record(bits) for bits in BITS]
        result = self.tie_out()
        self.assertEqual((result.gaps, result.verification), ([], 'legacy-audit'))

    def test_incomplete_records_are_a_gap(self):
        self.completions = self.completions[:3]
        self.assertGap('expected all of')

    def test_missing_oracle_pass_record_is_a_gap(self):
        self.audits = self.audits[:1]
        self.assertGap('missing a pass record')

    def test_failed_audit_record_is_a_gap_even_beside_a_pass(self):
        failed = {**oracle_record(), 'outcome': 'fail'}
        self.audits.append((3, failed))
        self.assertGap('line 3 .* outcome fail')

    def test_failed_negative_control_is_not_a_gap(self):
        self.audits.append((3, {**oracle_record(), 'outcome': 'fail', 'negative_control': True}))
        self.assertEqual(self.tie_out().gaps, [])

    def test_audits_from_different_sources_are_a_gap(self):
        self.audits = [(1, enumeration_record()), (2, oracle_record(source='source-b'))]
        self.assertGap('different audit sources')

    def test_fault_build_is_a_gap(self):
        enumeration = enumeration_record()
        enumeration['build_identity']['gpu']['fault'] = 3
        self.audits[0] = (1, enumeration)
        self.assertGap('not a fault-free build')

    def test_dump_from_another_build_is_a_gap(self):
        oracle = oracle_record()
        oracle['runs'][1]['native_dump']['identity']['build']['source'] = 'other'
        self.audits[1] = (2, oracle)
        self.assertGap('a dump reports build')

    def test_plan_hash_mismatch_in_either_audit_is_a_gap(self):
        for position, label in ((0, 'enumeration audit'), (1, 'oracle audit')):
            with self.subTest(audit=label):
                self.setUp()
                audit = copy.deepcopy(self.audits[position][1])
                audit['verified_plan_sha256']['11'] = 'another-plan'
                self.audits[position] = (position + 1, audit)
                self.assertGap('%s: B=11 verified plan another-plan' % label)

    def test_other_verifier_is_a_gap(self):
        oracle = oracle_record()
        oracle['plan_verified']['verifier'] = 'something.else'
        self.audits[1] = (2, oracle)
        self.assertGap('plans not verified by')

    def test_production_binary_hash_mismatch_is_a_gap(self):
        enumeration = enumeration_record()
        enumeration['binaries']['production_gpu']['sha256'] = 'rebuilt'
        self.audits[0] = (1, enumeration)
        self.assertGap('production binary rebuilt')

    def test_binary_of_record_mismatch_is_a_gap(self):
        self.binary = 'missing:bin/dual_lattice/preserved/tripal_dual_cuda.exe'
        self.assertGap('binary of record')

    def test_production_length_line_mismatch_is_a_gap(self):
        self.raw[PRODUCTION_RAW] = length_lines({10: 999})
        result = self.tie_out()
        self.assertRegex(' | '.join(result.gaps), 'B=10: production length line')
        self.assertEqual(result.length_lines_equal, 3)

    def test_incomplete_production_length_line_is_a_gap(self):
        self.raw[PRODUCTION_RAW] = length_lines(complete=0)
        self.assertGap('B=9: production length line')

    def test_unreadable_production_output_is_a_gap(self):
        del self.raw[PRODUCTION_RAW]
        self.assertGap('unreadable')

    def test_production_configuration_with_arguments_is_a_gap(self):
        enumeration = enumeration_record()
        enumeration['configurations'][0]['arguments'] = ['--weak']
        self.audits[0] = (1, enumeration)
        self.assertGap('without extra arguments')

    def test_oracle_run_missing_a_bit_length_is_a_gap(self):
        oracle = oracle_record()
        oracle['runs'][0]['complete'] = BITS[:3]
        self.audits[1] = (2, oracle)
        self.assertGap('completed')

    def test_oracle_runs_with_different_sample_rates_are_a_gap(self):
        oracle = oracle_record()
        oracle['runs'][0]['native_dump']['identity']['sample_config']['rates'] = '1:0'
        self.audits[1] = (2, oracle)
        self.assertGap('disagree on or lack the sample rates')

    def test_an_older_pass_pair_that_ties_out_is_used(self):
        stale = enumeration_record(source='source-b')
        self.audits = [(1, enumeration_record()), (2, oracle_record()), (3, stale)]
        result = self.tie_out()
        self.assertEqual((result.gaps, result.enumeration_line), ([], 1))

    def test_no_pair_ties_out_reports_the_latest_pair(self):
        self.audits = [(1, enumeration_record(source='source-b')), (2, oracle_record())]
        result = self.tie_out()
        self.assertEqual(result.enumeration_line, 1)
        self.assertIn('GAP', audit_tieout.describe(result))


class MainTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        (self.directory / 'raw').mkdir()
        (self.directory / PRODUCTION_RAW).write_text(length_lines())
        self.binary = self.directory / 'tripal_dual_cuda.exe'
        self.binary.write_bytes(b'binary bytes')
        binary_hash = audit_tieout.sha256_of(self.binary)
        self.completions = self.directory / 'completions.jsonl'
        self.completions.write_text(''.join(json.dumps({**completion(bits), 'binary_sha256': binary_hash}) + '\n'
                                            for bits in BITS))
        enumeration = enumeration_record()
        enumeration['binaries']['production_gpu']['sha256'] = binary_hash
        self.audits = self.directory / 'enumeration_audits.jsonl'
        self.audits.write_text(json.dumps(enumeration) + '\n\n' + json.dumps(oracle_record()) + '\n')

    def run_main(self, *extra):
        arguments = ['--hex-from', str(HEX), '--hex-to', str(HEX), '--completions', str(self.completions),
                     '--plan-audits', str(self.directory / 'absent.jsonl'), '--audits', str(self.audits),
                     '--binary', str(self.binary), *extra]
        with mock.patch.object(audit_tieout, 'REPOSITORY_ROOT', self.directory), \
                mock.patch('builtins.print') as printed:
            status = audit_tieout.main(arguments)
        return status, '\n'.join(str(call.args[0]) for call in printed.call_args_list)

    def test_exit_zero_and_summary_when_every_length_ties_out(self):
        status, output = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn('oracle line 3', output)   # blank line keeps the numbering
        self.assertIn('tie-out: 1 of 1 hex lengths pass (hex 3..3); sampled prunes checked 12; gaps 0', output)

    def test_exit_non_zero_on_a_gap(self):
        self.binary.write_bytes(b'a rebuilt binary')
        status, output = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn('tie-out: 0 of 1', output)

    def test_hex_length_without_records_is_a_gap(self):
        status, output = self.run_main('--hex-to', str(HEX + 1))
        self.assertEqual(status, 1)
        self.assertIn('hex 4: GAP', output)


if __name__ == '__main__':
    unittest.main()
