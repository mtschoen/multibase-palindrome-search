"""Engine-free tests of the enumeration audit command: source identity, build checks, shard groups, the flag-off
comparison and the handling of configurations that did not run.

The audited search is MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT) as
ported to src/dual. No binary runs here: configuration runs are replaced by stubs returning synthetic output.
"""

import pathlib
import tempfile
import unittest

from experiments.dual_lattice import enumeration_audit as audit
from experiments.dual_lattice import enumeration_checks as checks
from experiments.dual_lattice import oracle_sample_audit as sample_audit
from experiments.dual_lattice import source_identity
from experiments.dual_lattice.test_enumeration_audit import audit_of, pseudo_random_decision, simulate
from experiments.dual_lattice.enumeration_tree import build_tree


class SourceIdentityTests(unittest.TestCase):
    def make_tree(self, root):
        for relative in ['src/tripal_dual_cpu.c', 'src/tripal_dual_cuda.cu', 'src/dual/frontier.c',
                         *source_identity.SHARED_UNITS, 'src/dual/core.h', 'src/dual/audit_cuda.cuh']:
            path = pathlib.Path(root) / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('/* %s */\n' % relative)

    def test_identity_covers_units_and_every_header(self):
        with tempfile.TemporaryDirectory() as root:
            self.make_tree(root)
            self.assertIn('src/dual/core.h', source_identity.source_files('cpu', root))
            self.assertIn('src/dual/audit_cuda.cuh', source_identity.source_files('gpu', root))
            self.assertNotIn('src/tripal_dual_cuda.cu', source_identity.source_files('cpu', root))
            before = {engine: source_identity.source_identity(engine, root) for engine in ('cpu', 'gpu')}
            self.assertNotEqual(before['cpu'], before['gpu'])
            (pathlib.Path(root) / 'src/dual/core.h').write_text('/* edited */\n')
            for engine in ('cpu', 'gpu'):
                self.assertNotEqual(source_identity.source_identity(engine, root), before[engine])

    def test_unit_of_the_other_engine_does_not_change_the_identity(self):
        with tempfile.TemporaryDirectory() as root:
            self.make_tree(root)
            before = source_identity.source_identity('cpu', root)
            (pathlib.Path(root) / 'src/tripal_dual_cuda.cu').write_text('/* edited */\n')
            self.assertEqual(source_identity.source_identity('cpu', root), before)


class BuildIdentityTests(unittest.TestCase):
    def test_parse_build_line(self):
        self.assertEqual(audit.parse_build_identity('build source=abc fault=0\n'), ('abc', 0))
        with self.assertRaises(audit.AuditRunError):
            audit.parse_build_identity('usage: tripal_dual_cuda ...')

    def test_stale_unstamped_and_fault_builds_are_refused(self):
        self.assertEqual(audit.build_identity_failures('gpu', ('abc', 0), 'abc', negative_control=False), [])
        self.assertIn('stale', audit.build_identity_failures('gpu', ('abd', 0), 'abc', False)[0])
        self.assertIn('stale', audit.build_identity_failures('gpu', ('unstamped', 0), 'abc', False)[0])
        self.assertIn('fault build', audit.build_identity_failures('gpu', ('abc', 3), 'abc', False)[0])
        self.assertEqual(audit.build_identity_failures('gpu', ('abc', 3), 'abc', negative_control=True), [])
        self.assertIn('not a fault build',
                      audit.build_identity_failures('gpu', ('abc', 0), 'abc', negative_control=True)[0])


def shard_parts(tree, count, frontier=(4, 10)):
    nodes = simulate(tree, pseudo_random_decision(tree))
    parts = []
    for index in range(count):
        part = audit_of(tree, nodes[index::count])
        part.counts['shard'] = '%d/%d' % (index, count)
        part.frontier = frontier
        parts.append(part)
    return parts


class ShardGroupTests(unittest.TestCase):
    def setUp(self):
        self.tree = build_tree(119)

    def test_consistent_group_passes(self):
        self.assertEqual(checks.shard_group_failures('group', shard_parts(self.tree, 3)), [])

    def test_shards_with_different_frontiers_are_rejected(self):
        parts = shard_parts(self.tree, 3)
        parts[1].frontier = (5, 40)
        failures = checks.shard_group_failures('group', parts)
        self.assertTrue(any('frontier' in failure for failure in failures), failures)

    def test_missing_unknown_and_repeated_shards_are_rejected(self):
        parts = shard_parts(self.tree, 3)
        self.assertTrue(any('shards' in failure for failure in checks.shard_group_failures('g', parts[:2])))
        self.assertTrue(checks.shard_group_failures('g', parts + parts[:1]))
        parts[2].counts['shard'] = '2/4'
        self.assertTrue(checks.shard_group_failures('g', parts))
        parts[2].frontier = None
        self.assertTrue(any('frontier' in failure for failure in checks.shard_group_failures('g', parts)))


class LengthLineTests(unittest.TestCase):
    def test_flag_off_run_must_match_the_length_lines(self):
        tree = build_tree(120)
        reference = audit_of(tree, simulate(tree, pseudo_random_decision(tree)))
        plain = checks.LengthAudit(120)
        plain.counts = dict(reference.counts, hits=list(reversed(reference.counts['hits'])))
        self.assertEqual(checks.length_line_differences('plain', reference, plain), [])
        plain.counts = dict(reference.counts, prunes=reference.counts['prunes'] + 1)
        self.assertTrue(checks.length_line_differences('plain', reference, plain))
        plain.counts = dict(reference.counts, complete=False)
        self.assertTrue(checks.length_line_differences('plain', reference, plain))
        self.assertTrue(checks.length_line_differences('plain', reference, checks.LengthAudit(120)))


class AuditFlowTests(unittest.TestCase):
    """audit_hex_length with configuration runs replaced by a stub (hex 30: B = 117..120)."""

    def stub(self, failing=(), frontier_override=None):
        trees = {bits: build_tree(bits) for bits in range(117, 121)}
        nodes = {bits: simulate(tree, pseudo_random_decision(tree)) for bits, tree in trees.items()}

        def run(configuration, *unused):
            if configuration.name in failing:
                raise audit.AuditRunError('%s timed out' % configuration.name)
            audits = {}
            for bits, tree in trees.items():
                if configuration.shard:
                    index, count = configuration.shard
                    length = audit_of(tree, nodes[bits][index::count])
                    length.counts['shard'] = '%d/%d' % configuration.shard
                    length.frontier = (frontier_override or {}).get(configuration.name, (3, 12))
                else:
                    length = audit_of(tree, nodes[bits])
                if configuration.plain:
                    length.records = {}
                audits[bits] = length
            return audits, {'name': configuration.name}
        return run

    def run_audit(self, **stub_options):
        return audit.audit_hex_length(30, {}, None, ['cpu', 'gpu'], 'base', (2, 3), run=self.stub(**stub_options))

    def test_faithful_runs_pass_including_flag_off_runs(self):
        failures, summaries, tally = self.run_audit()
        self.assertEqual(failures, [])
        self.assertIn('gpu_plain', [summary['name'] for summary in summaries])
        self.assertEqual(tally['length_lines'], 8)

    def test_broken_shard_group_is_not_combined(self):
        failures, _, tally = self.run_audit(failing=['gpu_shards_3_adaptive_1'])
        self.assertIn('gpu_shards_3_adaptive_1 timed out', failures)
        self.assertIn('gpu_shards_3_adaptive: not combined, a shard did not run to completion', failures)
        self.assertEqual(len(failures), 2, failures)

    def test_failed_whole_run_marks_no_group(self):
        failures, _, _ = self.run_audit(failing=['gpu'])
        self.assertEqual(failures, ['gpu timed out'])

    def test_shard_with_another_frontier_is_rejected(self):
        failures, _, _ = self.run_audit(frontier_override={'gpu_shards_2_adaptive_1': (4, 30)})
        self.assertTrue(any('gpu_shards_2_adaptive' in failure and 'frontier' in failure for failure in failures))


class NegativeControlTests(unittest.TestCase):
    """A negative control is detected only by a check failure, never by a timeout or a crash."""

    def test_infrastructure_failures_do_not_count_as_detection(self):
        stub = AuditFlowTests('test_faithful_runs_pass_including_flag_off_runs')
        failures, _, tally = audit.audit_hex_length(30, {}, None, ['cpu', 'gpu'], 'base', (2,),
                                                    run=stub.stub(failing=['gpu', 'gpu_shards_2_adaptive_0']))
        self.assertEqual(len(failures), tally['infrastructure_failures'])
        self.assertEqual(audit.negative_control_outcome(failures, tally), 'negative_control_missed')
        tally['infrastructure_failures'] -= 1
        self.assertEqual(audit.negative_control_outcome(failures, tally), 'negative_control_detected')

    def test_audit_mismatch_is_a_detection_not_an_infrastructure_failure(self):
        def run(configuration, *unused):
            raise audit.AuditMismatchError('%s printed audit_mismatch' % configuration.name)
        failures, _, tally = audit.audit_hex_length(30, {}, None, ['cpu'], 'base', (), run=run)
        self.assertTrue(failures)
        self.assertEqual(tally['infrastructure_failures'], 0)
        self.assertEqual(audit.negative_control_outcome(failures, tally), 'negative_control_detected')

    def test_oracle_negative_control_needs_an_unjustified_prune_or_a_mismatch(self):
        timeout_only = {'failures': ['gpu timed out after 5 s'], 'runs': [], 'mismatch': False}
        self.assertFalse(sample_audit.negative_control_detected(**timeout_only))
        refused = {'failures': ['x'], 'runs': [{'counts': {'unjustified': 3}}], 'mismatch': False}
        self.assertTrue(sample_audit.negative_control_detected(**refused))
        incomplete = {'failures': ['x'], 'runs': [{'counts': {'unjustified': 0}}], 'mismatch': False}
        self.assertFalse(sample_audit.negative_control_detected(**incomplete))
        self.assertTrue(sample_audit.negative_control_detected(failures=['m'], runs=[], mismatch=True))


if __name__ == '__main__':
    unittest.main()
