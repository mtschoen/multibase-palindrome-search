"""Native tests of the prune oracle emitter: node line fields, the seeded sampler, the completeness trailers, the
sampled oracle audit command and its negative control.

The audited search is MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT) as
ported to src/dual. setUpModule builds only the CPU audit binary and its fault 6 build under bin/dual_lattice/audit
(stamped like `sh build.sh audit`); it never touches bin/tripal_dual_cpu or bin/tripal_dual_cuda. The GPU tests use
`.\\build_cuda.bat audit` output, fail when it is stale and skip when it is absent. Plans come from
bin/dual_lattice/parity_plans (dumped by test_parity_cpu).
"""

import collections
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from experiments.dual_lattice import enumeration_audit as audit
from experiments.dual_lattice import oracle_sample_audit as sample_audit
from experiments.dual_lattice import source_identity

ROOT = audit.REPOSITORY_ROOT
SUFFIX = audit.EXECUTABLE_SUFFIX
PLAN_ROOT = ROOT / 'bin' / 'dual_lattice' / 'parity_plans'
PLANS = PLAN_ROOT / '1-30'
CPU_WRONG_PRUNE = audit.AUDIT_ROOT / ('tripal_dual_cpu_fault6' + SUFFIX)
GPU_WRONG_PRUNE = audit.AUDIT_ROOT / ('tripal_dual_cuda_fault6' + SUFFIX)
CPU_WINDOW_COPY = audit.AUDIT_ROOT / ('tripal_dual_cpu_fault7' + SUFFIX)
GPU_WINDOW_COPY = audit.AUDIT_ROOT / ('tripal_dual_cuda_fault7' + SUFFIX)
SOURCES = ['src/tripal_dual_cpu.c', 'src/dual/search_cpu.c', 'src/dual/plan.c', 'src/dual/plan_load.c',
           'src/dual/audit.c']
TIMEOUT = 300    # a hang guard, never an assertion about speed
TINY = ['--frontier-depth', '0', '--node-budget', '7', '--buffer-capacity', '16']
# Keep about half of the nodes at every depth of hex 30, so sampling really selects.
HALF = ['--sample-rates', ','.join('%d=1' % depth for depth in range(1, 16))]
GPU_READY = audit.GPU_BINARY.exists() and GPU_WRONG_PRUNE.exists() and GPU_WINDOW_COPY.exists()


def setUpModule():
    if not PLANS.exists():
        raise unittest.SkipTest('parity plans not present (run test_parity_cpu once)')
    stamp = '-DDUAL_SOURCE_IDENTITY=' + source_identity.source_identity('cpu')
    for output, defines in ((audit.CPU_BINARY, []), (CPU_WRONG_PRUNE, ['-DDUAL_AUDIT_FAULT=6']),
                            (CPU_WINDOW_COPY, ['-DDUAL_AUDIT_FAULT=7'])):
        compilation = subprocess.run(['clang', '-O2', '-Wall', '-Wextra', stamp, *defines, '-o', str(output), *SOURCES],
                                     cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT)
        if compilation.returncode != 0 or compilation.stderr:
            raise AssertionError('building %s failed:\n%s' % (output.name, compilation.stderr))
    if GPU_READY:
        expected = source_identity.source_identity('gpu')
        for binary, fault in ((audit.GPU_BINARY, 0), (GPU_WRONG_PRUNE, 6), (GPU_WINDOW_COPY, 7)):
            if audit.query_build_identity(binary) != (expected, fault):
                raise AssertionError('%s is stale; rebuild with .\\build_cuda.bat audit' % binary.name)


def run(binary, hex_length, *arguments, plans=PLANS, check=True):
    completed = subprocess.run([str(binary), str(hex_length), str(hex_length), '--plan-dir', str(plans), *arguments],
                               capture_output=True, text=True, timeout=TIMEOUT)
    if check and completed.returncode != 0:
        raise AssertionError('%s exited %d: %s' % (binary.name, completed.returncode, completed.stderr))
    return completed


def node_set(text):
    return sample_audit.node_lines(text)


def trailer_problems(text):
    """Per (B, d): node lines printed must equal the `sample` count; every complete length has sample-complete."""
    lines = collections.Counter()
    for line in text.splitlines():
        if line.startswith('node '):
            values = dict(field.split('=', 1) for field in line.split()[1:])
            lines[(values['B'], values['d'])] += 1
    counts = {(bits, depth): count for bits, per_depth in sample_audit.emitted_counts(text).items()
              for depth, count in per_depth.items()}
    problems = ['%s: %d lines, emitted=%d' % (key, lines[key], counts.get(key)) for key in set(lines) | set(counts)
                if lines[key] != counts.get(key, 0)]
    complete = {line.split('=', 1)[1] for line in text.splitlines() if line.startswith('sample-complete ')}
    lengths = {line.split()[1].split('=')[1] for line in text.splitlines() if line.startswith('length ')}
    if complete != lengths:
        problems.append('sample-complete for %s, lengths %s' % (sorted(complete), sorted(lengths)))
    return problems


def oracle_on(text, plans, brute_force_below=None):
    """Convert and check a dump with the oracle's command line; returns (exit status, stdout)."""
    with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
        raw = pathlib.Path(directory) / 'dump.txt'
        raw.write_text(text, encoding='utf-8')
        subprocess.run([sys.executable, '-B', '-m', 'experiments.dual_lattice.prune_oracle', 'convert', '--native',
                        str(raw), '--output', str(raw.with_suffix('.jsonl'))], cwd=ROOT, capture_output=True)
        command = [sys.executable, '-B', '-m', 'experiments.dual_lattice.prune_oracle', 'check', '--nodes',
                   str(raw.with_suffix('.jsonl')), '--plan-dir', str(plans), '--audit-file',
                   str(pathlib.Path(directory) / 'audits.jsonl')]
        if brute_force_below:
            command += ['--brute-force-below', str(brute_force_below)]
        checked = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        return checked.returncode, checked.stdout


class CpuEmitterTests(unittest.TestCase):
    def test_pruning_lines_carry_the_oracle_fields(self):
        lines = run(audit.CPU_BINARY, 20, '--dump-nodes').stdout.splitlines()
        dual = [line for line in lines if 'outcome=dual' in line]
        two_adic = [line for line in lines if 'outcome=two_adic' in line]
        self.assertTrue(dual and two_adic)
        self.assertTrue(all(' K=' in line and ' window=' in line and ' prefix=' in line for line in dual))
        self.assertFalse(any(' window=-1' in line for line in dual))
        self.assertTrue(all(' prefix=' in line and ' K=' not in line for line in two_adic))

    def test_trailers_count_the_printed_lines(self):
        for arguments in (['--dump-nodes'], ['--sample-nodes', '3', *HALF], ['--sample-nodes', '3']):
            self.assertEqual(trailer_problems(run(audit.CPU_BINARY, 30, *arguments).stdout), [], arguments)
        text = run(audit.CPU_BINARY, 30, '--dump-nodes').stdout.splitlines()
        first_node = next(index for index, line in enumerate(text) if line.startswith('node '))
        self.assertTrue(trailer_problems('\n'.join(text[:first_node] + text[first_node + 1:])))   # the check can fail
        self.assertTrue(trailer_problems('\n'.join(line for line in text if not line.startswith('sample-complete'))))

    def test_seed_selects_a_strict_subset_and_another_seed_another_one(self):
        everything = node_set(run(audit.CPU_BINARY, 30, '--dump-nodes').stdout)
        first = node_set(run(audit.CPU_BINARY, 30, '--sample-nodes', '3', *HALF).stdout)
        again = node_set(run(audit.CPU_BINARY, 30, '--sample-nodes', '3', *HALF).stdout)
        other = node_set(run(audit.CPU_BINARY, 30, '--sample-nodes', '4', *HALF).stdout)
        self.assertEqual(first, again)
        self.assertTrue(set(first) < set(everything) and 0 < len(first))
        self.assertNotEqual(first, other)
        all_rates = ['--sample-rates', ','.join('%d=0' % depth for depth in range(1, 16))]
        self.assertEqual(node_set(run(audit.CPU_BINARY, 30, '--sample-nodes', '9', *all_rates).stdout), everything)

    def test_bad_sample_options_are_usage_errors(self):
        for arguments in (['--sample-nodes', 'x'], ['--sample-nodes', '1x'], ['--sample-nodes', '-1'],
                          ['--sample-nodes', '18446744073709551616'], ['--sample-nodes', '1', '--sample-rates', '3=64'],
                          ['--sample-nodes', '1', '--sample-rates', '0=1'], ['--sample-nodes', '1', '--sample-rates', '3=1,'],
                          ['--sample-rates', '3=1'], ['--dump-nodes', '--sample-rates', '3=1']):
            for binary in [audit.CPU_BINARY] + ([audit.GPU_BINARY] if GPU_READY else []):
                self.assertEqual(run(binary, 5, *arguments, check=False).returncode, 2, (binary.name, arguments))
        self.assertIn('seed=18446744073709551615',
                      run(audit.CPU_BINARY, 5, '--sample-nodes', '18446744073709551615').stdout)

    def test_window_copy_agrees_with_the_dual_decision_and_a_perturbed_copy_is_caught(self):
        """Every examined child of a dual-active node is cross-checked; hex 20 has 60 dual prunes."""
        clean = run(audit.CPU_BINARY, 20, '--depth-stats')
        self.assertNotIn('audit_mismatch', clean.stdout)
        perturbed = run(CPU_WINDOW_COPY, 20, '--depth-stats', check=False)
        self.assertEqual(perturbed.returncode, 3)
        self.assertRegex(perturbed.stdout, r'audit_mismatch node B=\d+ d=\d+ lo=[0-9a-f]+')

    def test_failed_convert_never_checks_a_stale_converted_file(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            raw = pathlib.Path(directory) / 'dump.txt'
            raw.write_text(run(audit.CPU_BINARY, 20, '--dump-nodes').stdout, encoding='utf-8')
            audits = pathlib.Path(directory) / 'audits.jsonl'
            good = sample_audit.oracle_check(raw, PLANS, 'good', None, audits)
            self.assertEqual(good['outcome'], 'pass')
            self.assertTrue(raw.with_suffix('.jsonl').exists())          # a converted file from the good run
            raw.write_text(raw.read_text(encoding='utf-8') + 'node B=77 d=1 outcome=dual\n', encoding='utf-8')
            bad = sample_audit.oracle_check(raw, PLANS, 'bad', None, audits)
            self.assertNotEqual(bad['convert_exit'], 0)
            self.assertEqual(bad['outcome'], 'convert_failed')
            self.assertFalse(raw.with_suffix('.jsonl').exists())

    def test_oracle_justifies_every_prune_of_small_lengths(self):
        for hex_length in (10, 20, 30):
            status, output = oracle_on(run(audit.CPU_BINARY, hex_length, '--dump-nodes').stdout, PLANS, 72)
            self.assertEqual(status, 0, output[-600:])
            self.assertIn('unjustified=0', output)

    def test_dump_cut_after_one_length_fails_the_audit_although_the_oracle_passes_it(self):
        text = run(audit.CPU_BINARY, 20, '--dump-nodes').stdout.splitlines()
        cut = next(index for index, line in enumerate(text) if line.startswith('sample-complete ')) + 1
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            results = {}
            for name, lines in (('whole', text), ('truncated', text[:cut])):
                raw = pathlib.Path(directory) / (name + '.txt')
                raw.write_text('\n'.join(lines) + '\n', encoding='utf-8')
                results[name] = sample_audit.oracle_check(raw, PLANS, name, None,
                                                          pathlib.Path(directory) / 'audits.jsonl')
                self.assertEqual(results[name]['dump_file_sha256'], hashlib.sha256(raw.read_bytes()).hexdigest())
        self.assertEqual(results['truncated']['outcome'], 'pass')          # the oracle alone cannot tell
        self.assertEqual(results['truncated']['complete'], [77])
        expected = [77, 78, 79, 80]
        self.assertEqual(sample_audit.completion_failures('whole', results['whole'], expected), [])
        failures = sample_audit.completion_failures('truncated', results['truncated'], expected)
        self.assertTrue(failures and '78' in failures[0], failures)

    def test_wrong_prune_is_refused_by_the_oracle_even_without_the_fault_marker(self):
        text = run(CPU_WRONG_PRUNE, 20, '--dump-nodes').stdout
        self.assertIn('fault_build fault=6', text)
        stripped = '\n'.join(line for line in text.splitlines() if not line.startswith(('fault_build', 'build ')))
        status, output = oracle_on(stripped, PLANS)
        self.assertEqual(status, 1)
        self.assertRegex(output, r'unjustified=[1-9]')


@unittest.skipUnless(GPU_READY, 'GPU audit builds absent (.\\build_cuda.bat audit)')
class GpuEmitterTests(unittest.TestCase):
    def test_same_seed_same_set_on_cpu_gpu_shards_and_resumes(self):
        arguments = ['--sample-nodes', '11', *HALF]
        cpu = node_set(run(audit.CPU_BINARY, 30, *arguments).stdout)
        gpu = node_set(run(audit.GPU_BINARY, 30, *arguments).stdout)
        resumed = run(audit.GPU_BINARY, 30, *arguments, *TINY, '--diagnostics').stdout
        shards = [run(audit.GPU_BINARY, 30, *arguments, '--frontier-depth', '3', '--shard', '%d/3' % index).stdout
                  for index in range(3)]
        self.assertTrue(cpu)
        self.assertEqual(gpu, cpu)
        self.assertEqual(node_set(resumed), cpu)
        self.assertTrue(any(value['overflow_reruns'] for value in audit.parse_diagnostics(resumed).values()))
        self.assertEqual(sorted(line for text in shards for line in node_set(text)), cpu)
        for text in [resumed, *shards]:
            self.assertEqual(trailer_problems(text), [])
        self.assertNotEqual(node_set(run(audit.GPU_BINARY, 30, '--sample-nodes', '12', *HALF).stdout), cpu)

    def test_exhaustive_gpu_dump_with_re_runs_passes_the_oracle(self):
        text = run(audit.GPU_BINARY, 20, '--dump-nodes', *TINY).stdout
        self.assertEqual(trailer_problems(text), [])
        self.assertEqual(node_set(text), node_set(run(audit.CPU_BINARY, 20, '--dump-nodes').stdout))
        status, output = oracle_on(text, PLANS, 72)
        self.assertEqual(status, 0, output[-600:])

    @unittest.skipUnless((PLAN_ROOT / '64-64').exists(), 'hex 64 parity plans absent')
    def test_sampled_audit_command_passes_at_hex_64_and_its_shards_agree(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            status = sample_audit.main(['run', '--hex', '64', '--plan-dir', str(PLAN_ROOT / '64-64'), '--seed', '5',
                                        '--sample-rates', ','.join('%d=8' % depth for depth in range(9, 33)),
                                        '--shards', '2', '--output-dir', directory,
                                        '--record', str(pathlib.Path(directory) / 'records.jsonl')])
            self.assertEqual(status, 0)

    def test_shards_without_subtrees_do_not_fail_the_audit(self):
        """At hex 30 the adaptive frontier holds the whole tree, so shards 1 and 2 emit nothing; the union check still
        covers them, and the unsharded dump must not be empty."""
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            status = sample_audit.main(['run', '--hex', '30', '--plan-dir', str(PLANS), '--exhaustive', '--shards', '3',
                                        '--output-dir', directory,
                                        '--record', str(pathlib.Path(directory) / 'records.jsonl')])
            self.assertEqual(status, 0)

    def test_gpu_window_copy_is_cross_checked_on_device(self):
        clean = run(audit.GPU_BINARY, 20, '--depth-stats', '--frontier-depth', '2')
        self.assertNotIn('audit_mismatch', clean.stdout)
        perturbed = run(GPU_WINDOW_COPY, 20, '--depth-stats', '--frontier-depth', '2', check=False)
        self.assertEqual(perturbed.returncode, 3)
        self.assertIn('audit_mismatch node B=', perturbed.stdout)

    def test_both_audit_commands_detect_the_perturbed_window_copy(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            record = str(pathlib.Path(directory) / 'records.jsonl')
            enumeration = ['run', '--hex', '20', '--engine', 'gpu', '--plan-dir', str(PLANS), '--shards', '',
                           '--gpu-binary', str(GPU_WINDOW_COPY), '--record', record, '--raw-dir', directory]
            self.assertEqual(audit.main(enumeration), 2)
            self.assertEqual(audit.main(enumeration + ['--negative-control']), 0)
            oracle = ['run', '--hex', '20', '--plan-dir', str(PLANS), '--exhaustive', '--binary', str(GPU_WINDOW_COPY),
                      '--output-dir', directory, '--record', record]
            self.assertEqual(sample_audit.main(oracle), 2)
            self.assertEqual(sample_audit.main(oracle + ['--negative-control']), 0)
            entries = [json.loads(line) for line in pathlib.Path(record).read_text().splitlines()]
            self.assertEqual([entry['outcome'] for entry in entries], ['negative_control_detected'] * 2)
            self.assertTrue(all(any('audit_mismatch' in failure for failure in entry['failures']) for entry in entries))

    def test_sampled_audit_command_refuses_and_detects_a_wrong_prune_build(self):
        with tempfile.TemporaryDirectory(dir=audit.AUDIT_ROOT) as directory:
            arguments = ['run', '--hex', '20', '--plan-dir', str(PLANS), '--exhaustive', '--binary',
                         str(GPU_WRONG_PRUNE), '--output-dir', directory,
                         '--record', str(pathlib.Path(directory) / 'records.jsonl')]
            self.assertEqual(sample_audit.main(arguments), 2)
            self.assertEqual(sample_audit.main(arguments + ['--negative-control']), 0)


if __name__ == '__main__':
    unittest.main()
