"""Native tests of the enumeration audit: the audit builds of tripal_dual_cpu and tripal_dual_cuda, and their TEST
ONLY fault-injection builds, checked by enumeration_audit.

The audited search is MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT) as
ported to src/dual. setUpModule builds only the CPU audit binaries under bin/dual_lattice/audit (`sh build.sh audit`
does the same); it never touches bin/tripal_dual_cpu or bin/tripal_dual_cuda. The GPU tests use the output of
`.\\build_cuda.bat audit` and skip when it is absent (rebuild it after changing the sources). Plans come from
bin/dual_lattice/parity_plans/1-30 (dumped by test_parity_cpu); the tests skip without them.
"""

import json
import pathlib
import subprocess
import tempfile
import unittest

from experiments.dual_lattice import enumeration_audit as audit
from experiments.dual_lattice import enumeration_checks as checks
from experiments.dual_lattice import source_identity
from experiments.dual_lattice.enumeration_tree import build_tree

ROOT = audit.REPOSITORY_ROOT
SUFFIX = audit.EXECUTABLE_SUFFIX
PLANS = ROOT / 'bin' / 'dual_lattice' / 'parity_plans' / '1-30'
CPU_FAULT = audit.AUDIT_ROOT / ('tripal_dual_cpu_fault4' + SUFFIX)
GPU_FAULTS = {number: audit.AUDIT_ROOT / ('tripal_dual_cuda_fault%d%s' % (number, SUFFIX)) for number in (1, 2, 3, 5)}
SOURCES = ['src/tripal_dual_cpu.c', 'src/dual/search_cpu.c', 'src/dual/plan.c', 'src/dual/plan_load.c',
           'src/dual/audit.c']
TIMEOUT = 120    # a hang guard, never an assertion about speed
# Settings that force constant resumption, resume-buffer growth and overflow re-runs on tiny lengths.
TINY = ['--frontier-depth', '0', '--node-budget', '7', '--buffer-capacity', '16']


def setUpModule():
    if not PLANS.exists():
        raise unittest.SkipTest('parity plans not present (run test_parity_cpu once)')
    audit.AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = '-DDUAL_SOURCE_IDENTITY=' + source_identity.source_identity('cpu')
    for output, defines in ((audit.CPU_BINARY, []), (CPU_FAULT, ['-DDUAL_AUDIT_FAULT=4'])):
        compilation = subprocess.run(['clang', '-O2', '-Wall', '-Wextra', stamp, *defines, '-o', str(output), *SOURCES],
                                     cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT)
        if compilation.returncode != 0 or compilation.stderr:
            raise AssertionError('building %s failed:\n%s' % (output.name, compilation.stderr))


def run(binary, hex_from, hex_to, *arguments):
    completed = subprocess.run([str(binary), str(hex_from), str(hex_to), '--plan-dir', str(PLANS), *arguments],
                               capture_output=True, text=True, timeout=TIMEOUT)
    if completed.returncode != 0:
        raise AssertionError('%s exited %d: %s' % (binary.name, completed.returncode, completed.stderr))
    return completed.stdout


def failures_of(text, exhaustive=False):
    failures = []
    for bits, length_audit in checks.parse_output(text).items():
        tree = build_tree(bits)
        failures += checks.conservation_failures(tree, length_audit)
        if exhaustive:
            failures += checks.exhaustive_failures(tree, length_audit)
    return failures


class CpuAuditTests(unittest.TestCase):
    def test_build_identity_is_the_working_tree_and_fault_builds_say_so(self):
        expected = source_identity.source_identity('cpu')
        self.assertEqual(audit.query_build_identity(audit.CPU_BINARY), (expected, 0))
        self.assertEqual(audit.query_build_identity(CPU_FAULT), (expected, 4))
        self.assertNotIn('fault_build', run(audit.CPU_BINARY, 5, 5))
        self.assertIn('fault_build fault=4', run(CPU_FAULT, 5, 5))       # marked even without audit flags

    def test_every_small_length_is_enumerated_exactly(self):
        text = run(audit.CPU_BINARY, 1, 12, '--dump-nodes')
        self.assertEqual(len(checks.parse_output(text)), 48)
        self.assertEqual(failures_of(text, exhaustive=True), [])

    def test_depth_stats_leave_the_counts_unchanged(self):
        plain = run(audit.CPU_BINARY, 25, 30)
        audited = run(audit.CPU_BINARY, 25, 30, '--depth-stats')
        self.assertEqual(plain.splitlines(), [line for line in audited.splitlines()
                                              if not line.startswith(('audit ', 'depth ', 'build '))])
        self.assertEqual(failures_of(audited), [])

    def test_skipped_child_is_detected(self):
        failures = failures_of(run(CPU_FAULT, 30, 30, '--depth-stats'))
        self.assertTrue(any('(-1)' in failure for failure in failures), failures)
        self.assertTrue(any('linear fingerprint' in failure for failure in failures), failures)


@unittest.skipUnless(audit.GPU_BINARY.exists() and all(path.exists() for path in GPU_FAULTS.values()),
                     'GPU audit builds absent (.\\build_cuda.bat audit)')
class GpuAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        expected = source_identity.source_identity('gpu')
        for number, binary in [(0, audit.GPU_BINARY), *GPU_FAULTS.items()]:
            built = audit.query_build_identity(binary)
            if built != (expected, number):
                raise AssertionError('%s is stale: it reports %s, the working tree needs (%s, %d); rebuild with '
                                     '.\\build_cuda.bat audit' % (binary.name, built, expected, number))

    def test_resumed_and_re_run_launches_are_counted_once(self):
        text = run(audit.GPU_BINARY, 10, 10, '--dump-nodes', '--diagnostics', *TINY)
        self.assertEqual(failures_of(text, exhaustive=True), [])
        self.assertTrue(any(value['overflow_reruns'] for value in audit.parse_diagnostics(text).values()))
        cpu = checks.parse_output(run(audit.CPU_BINARY, 10, 10, '--depth-stats'))
        for bits, gpu_audit in checks.parse_output(text).items():
            self.assertEqual(checks.record_differences('gpu', cpu[bits], gpu_audit), [])

    def test_depth_stats_leave_the_counts_unchanged(self):
        """Length lines only: launch counts depend on the order resumed items come back, which atomics decide."""
        def length_lines(text):
            return [line for line in text.splitlines() if line.startswith(('length ', 'HIT '))]
        plain = run(audit.GPU_BINARY, 30, 30, *TINY)
        audited = run(audit.GPU_BINARY, 30, 30, '--depth-stats', *TINY)
        self.assertEqual(length_lines(plain), length_lines(audited))

    def detected(self, number, *arguments, hex_length=30):
        text = run(GPU_FAULTS[number], hex_length, hex_length, '--depth-stats', *arguments)
        self.assertIn('fault_build fault=%d' % number, text)
        return failures_of(text)

    def assert_count_and_fingerprint(self, failures, sign):
        """The examined count is off in the given direction and the linear fingerprint also disagrees."""
        self.assertTrue(any('expected fan_out' in failure and '(%s' % sign in failure for failure in failures), failures)
        self.assertTrue(any('linear fingerprint' in failure for failure in failures), failures)

    def test_dropped_frontier_subtree_is_detected(self):
        self.assert_count_and_fingerprint(self.detected(1, '--frontier-depth', '3'), '-')

    def test_frontier_subtree_run_twice_is_detected(self):
        self.assert_count_and_fingerprint(self.detected(2, '--frontier-depth', '3'), '+')

    def test_dropped_resumed_item_is_detected(self):
        self.assert_count_and_fingerprint(self.detected(3, *TINY), '-')

    def test_count_preserving_substitution_is_caught_by_the_fingerprint(self):
        """Fault 5 at the deepest frontier (hex 10: B=39 has 10 subtrees at depth 4 whose children are all leaves):
        one subtree lost and another run twice, so every count still balances."""
        failures = self.detected(5, '--frontier-depth', '64', hex_length=10)
        self.assertFalse(any('expected fan_out' in failure or 'length line' in failure for failure in failures),
                         failures)
        self.assertTrue(any('linear fingerprint' in failure for failure in failures), failures)

    def test_shards_with_different_frontiers_are_rejected(self):
        parts = [audit_of_run for index, depth in ((0, '3'), (1, '4'))
                 for audit_of_run in checks.parse_output(run(audit.GPU_BINARY, 30, 30, '--depth-stats', '--shard',
                                                             '%d/2' % index, '--frontier-depth', depth)).values()]
        failures = checks.shard_group_failures('mixed', parts)
        self.assertTrue(any('B=120' in failure and 'frontier' in failure for failure in failures), failures)
        same = [audit_of_run for index in (0, 1)
                for audit_of_run in checks.parse_output(run(audit.GPU_BINARY, 30, 30, '--depth-stats', '--shard',
                                                            '%d/2' % index, '--frontier-depth', '3')).values()]
        self.assertEqual(checks.shard_group_failures('same', same), [])

    def test_audit_command_writes_a_passing_record(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            record = pathlib.Path(directory) / 'audits.jsonl'
            status = audit.main(['run', '--hex', '9', '--plan-dir', str(PLANS), '--matrix', 'full', '--dump-nodes',
                                 '--timeout', str(TIMEOUT), '--record', str(record), '--raw-dir', directory])
            self.assertEqual(status, 0)
            entry = json.loads(record.read_text().splitlines()[-1])
            self.assertEqual((entry['outcome'], entry['bit_lengths']), ('pass', [33, 34, 35, 36]))
            self.assertEqual(set(entry['binaries']), {'cpu', 'gpu'})
            self.assertEqual(set(entry['verified_plan_sha256']), {'33', '34', '35', '36'})

    def test_audit_command_fails_on_a_faulty_binary(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            record = pathlib.Path(directory) / 'audits.jsonl'
            arguments = ['run', '--hex', '30', '--engine', 'gpu', '--plan-dir', str(PLANS), '--matrix', 'full',
                         '--shards', '', '--gpu-binary', str(GPU_FAULTS[3]), '--timeout', str(TIMEOUT),
                         '--record', str(record), '--raw-dir', directory]
            self.assertEqual(audit.main(arguments), 2)               # a fault build is refused outright
            self.assertFalse(record.exists())
            self.assertEqual(audit.main(arguments + ['--negative-control']), 0)
            entry = json.loads(record.read_text().splitlines()[-1])
            self.assertEqual(entry['outcome'], 'negative_control_detected')
            self.assertEqual(entry['build_identity']['gpu']['fault'], 3)

    def test_audit_command_compares_a_production_binary(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            record = pathlib.Path(directory) / 'audits.jsonl'
            status = audit.main(['run', '--hex', '9', '--plan-dir', str(PLANS), '--shards', '2',
                                 '--production-gpu', str(audit.GPU_BINARY), '--production-cpu', str(audit.CPU_BINARY),
                                 '--timeout', str(TIMEOUT), '--record', str(record), '--raw-dir', directory])
            self.assertEqual(status, 0)
            entry = json.loads(record.read_text().splitlines()[-1])
            self.assertEqual(entry['checks']['length_lines'], 16)     # cpu, gpu, two production runs x 4 lengths
            self.assertIn('production_gpu', entry['binaries'])


if __name__ == '__main__':
    unittest.main()
