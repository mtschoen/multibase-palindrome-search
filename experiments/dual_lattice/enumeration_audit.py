"""Enumeration conservation audit of the dual-lattice search: does the search examine every child of every unpruned
node exactly once, on the CPU and the GPU, sharded or not, across resumes, buffer growth and overflow re-runs?

The audited search is MuditAtrey's certified search for numbers palindromic in bases 2, 10 and 16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs` in engine/src/search.c) as ported to src/dual.
This module adds no search logic. It runs the audit builds (`sh build.sh audit`, `.\\build_cuda.bat audit`) with
--depth-stats (and, at small lengths, --dump-nodes) in several configurations and checks the output with
enumeration_checks against the independent tree of enumeration_tree.

Usage:
  python -B -m experiments.dual_lattice.enumeration_audit run --hex H [--engine cpu] [--engine gpu]
      [--plan-dir DIR] [--matrix base|full] [--shards 2,3,7] [--dump-nodes] [--timeout S] [--record PATH]

The plans are verified (plan_audit) and the searches read a private copy of the verified bytes. One JSONL record
per invocation goes to bin/dual_lattice/audit/enumeration_audits.jsonl naming the binary hashes, the verified plan
hashes, every configuration with its GPU launch and overflow re-run counts, and the outcome. Raw output stays
under bin/dual_lattice/audit/raw. Exit status 0 when every check passed, 1 otherwise.
"""

import argparse
import dataclasses
import json
import pathlib
import subprocess
import sys
import time

from experiments.dual_lattice import enumeration_checks as checks
from experiments.dual_lattice import plan_audit
from experiments.dual_lattice.enumeration_tree import build_tree
from experiments.dual_lattice.run_lengths import bit_lengths_of, git_identity, relative_to_repository, sha256_of

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXECUTABLE_SUFFIX = '.exe' if sys.platform == 'win32' else ''
AUDIT_ROOT = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'audit'
CPU_BINARY = AUDIT_ROOT / ('tripal_dual_cpu_audit' + EXECUTABLE_SUFFIX)
GPU_BINARY = AUDIT_ROOT / ('tripal_dual_cuda_audit' + EXECUTABLE_SUFFIX)
RECORD_PATH = AUDIT_ROOT / 'enumeration_audits.jsonl'
RAW_DIRECTORY = AUDIT_ROOT / 'raw'
DEFAULT_SHARDS = (2, 3, 7)

# Configurations that must visit the same tree as the default run (same task cut).
GPU_SAME_TREE = {
    'resume_tiny_buffers': ['--frontier-depth', '0', '--node-budget', '7', '--buffer-capacity', '16'],
    'resume_overflow': ['--frontier-depth', '0', '--node-budget', '64', '--buffer-capacity', '4'],
    'frontier_depth_3': ['--frontier-depth', '3'],
    'small_batches': ['--buffer-capacity', '16'],
}
# Configurations with another task cut: compared by cut_consistency_failures.
CUT_VARIANTS = {'cut_0': ['--cut', '0'], 'cut_4': ['--cut', '4']}
SHARD_FRONTIERS = {'adaptive': [], 'frontier_depth_3': ['--frontier-depth', '3']}


class AuditRunError(Exception):
    """A configuration that could not be run or parsed."""


@dataclasses.dataclass
class Configuration:
    name: str
    engine: str
    arguments: list
    kind: str = 'same_tree'         # reference, same_tree, cut, shard
    shard: tuple = None             # (index, count)
    group: str = None               # shard runs of one group are combined


def configurations(engines, matrix, shard_counts):
    """The runs of one audit. The first is the reference every other whole run is compared with."""
    result = []
    if 'cpu' in engines:
        result.append(Configuration('cpu', 'cpu', [], 'reference'))
    if 'gpu' in engines:
        result.append(Configuration('gpu', 'gpu', [], 'reference' if not result else 'same_tree'))
    if matrix == 'full':
        if 'gpu' in engines:
            result += [Configuration('gpu_' + name, 'gpu', arguments) for name, arguments in GPU_SAME_TREE.items()]
            result += [Configuration('gpu_' + name, 'gpu', arguments, 'cut') for name, arguments in CUT_VARIANTS.items()]
        if 'cpu' in engines:
            result += [Configuration('cpu_' + name, 'cpu', arguments, 'cut') for name, arguments in CUT_VARIANTS.items()]
    if 'gpu' in engines:
        frontiers = SHARD_FRONTIERS if matrix == 'full' else {'adaptive': []}
        for frontier_name, arguments in frontiers.items():
            for count in shard_counts:
                group = 'gpu_shards_%d_%s' % (count, frontier_name)
                result += [Configuration('%s_%d' % (group, index), 'gpu', arguments + ['--shard', '%d/%d' % (index, count)],
                                         'shard', (index, count), group) for index in range(count)]
    return result


def parse_diagnostics(text):
    """{bit_length: {frontier_depth, subtrees, launches, overflow_reruns}} from GPU --diagnostics lines."""
    result = {}
    for line in text.splitlines():
        if line.startswith('frontier '):
            values = dict(field.split('=', 1) for field in line.split()[1:])
            result[int(values['B'])] = {'frontier_depth': int(values['depth']), 'subtrees': int(values['subtrees']),
                                        'launches': int(values['launches']),
                                        'overflow_reruns': int(values['overflow_reruns'])}
    return result


def run_configuration(configuration, binaries, hex_length, plan_directory, dump_nodes, timeout, raw_directory):
    command = [str(binaries[configuration.engine]), str(hex_length), str(hex_length), '--plan-dir', str(plan_directory),
               '--dump-nodes' if dump_nodes else '--depth-stats', *configuration.arguments]
    if configuration.engine == 'gpu':
        command.append('--diagnostics')
    raw_path = raw_directory / ('hex%d_%s.out' % (hex_length, configuration.name))
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with open(raw_path, 'w', encoding='utf-8') as raw_file:
        try:
            exit_code = subprocess.run(command, stdout=raw_file, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            raise AuditRunError('%s timed out after %s s' % (configuration.name, timeout)) from None
    seconds = time.perf_counter() - started
    text = raw_path.read_text(encoding='utf-8')
    if exit_code != 0:
        raise AuditRunError('%s exited %d (output in %s)' % (configuration.name, exit_code, raw_path))
    summary = {'name': configuration.name, 'engine': configuration.engine, 'arguments': configuration.arguments,
               'kind': configuration.kind, 'seconds': round(seconds, 3),
               'raw_output': relative_to_repository(raw_path)}
    if configuration.engine == 'gpu':
        summary['diagnostics'] = {str(bits): value for bits, value in parse_diagnostics(text).items()}
    return checks.parse_output(text), summary


def check_lengths(expected_bits, audits, label):
    failures = []
    for bits in expected_bits:
        audit = audits.get(bits)
        if audit is None or audit.counts is None or not audit.counts['complete']:
            failures.append('%s B=%d: no complete length line' % (label, bits))
    return failures


def audit_hex_length(hex_length, binaries, plan_directory, engines, matrix='base', shard_counts=DEFAULT_SHARDS,
                     dump_nodes=False, timeout=None, raw_directory=RAW_DIRECTORY):
    """Runs every configuration and checks it. Returns (failures, configuration summaries, check tally)."""
    expected_bits = bit_lengths_of(hex_length)
    trees = {bits: build_tree(bits) for bits in expected_bits}
    failures, summaries, tally = [], [], {'conservation': 0, 'exhaustive': 0, 'comparisons': 0}
    reference, groups, broken_groups = None, {}, set()
    for configuration in configurations(engines, matrix, shard_counts):
        try:
            audits, summary = run_configuration(configuration, binaries, hex_length, plan_directory, dump_nodes,
                                                timeout, raw_directory)
        except (AuditRunError, checks.AuditFormatError) as error:
            failures.append(str(error))
            broken_groups.add(configuration.group)
            continue
        summaries.append(summary)
        if configuration.kind == 'shard':
            groups.setdefault(configuration.group, []).extend(audits.values())
            failures += check_lengths(expected_bits, audits, configuration.name)
            continue
        failures += whole_run_failures(configuration.name, trees, audits, dump_nodes, tally)
        if configuration.kind == 'reference':
            reference = audits
        elif reference is not None:
            failures += compare_with_reference(configuration, reference, audits, trees, tally)
    for group, parts in groups.items():
        if group in broken_groups:
            failures.append('%s: not combined, a shard did not run to completion' % group)
            continue
        combined = checks.combine_shards(parts)
        failures += whole_run_failures(group, trees, combined, dump_nodes, tally)
        if reference is not None:
            failures += compare_with_reference(Configuration(group, 'gpu', [], 'same_tree'), reference, combined,
                                               trees, tally)
    return failures, summaries, tally


def whole_run_failures(label, trees, audits, dump_nodes, tally):
    failures = check_lengths(sorted(trees), audits, label)
    for bits, tree in trees.items():
        if bits not in audits:
            continue
        failures += ['%s: %s' % (label, failure) for failure in checks.conservation_failures(tree, audits[bits])]
        tally['conservation'] += 1
        if dump_nodes:
            failures += ['%s: %s' % (label, failure) for failure in checks.exhaustive_failures(tree, audits[bits])]
            tally['exhaustive'] += 1
    return failures


def compare_with_reference(configuration, reference, audits, trees, tally):
    failures = []
    for bits, tree in trees.items():
        if bits not in reference or bits not in audits:
            continue
        label = '%s vs reference' % configuration.name
        if configuration.kind == 'cut':
            failures += checks.cut_consistency_failures(label, reference[bits], audits[bits], tree.depth_max)
        else:
            failures += checks.record_differences(label, reference[bits], audits[bits])
        tally['comparisons'] += 1
    return failures


def command_run(arguments):
    engines = arguments.engine or ['cpu', 'gpu']
    binaries = {'cpu': pathlib.Path(arguments.cpu_binary), 'gpu': pathlib.Path(arguments.gpu_binary)}
    for engine in engines:
        if not binaries[engine].exists():
            print('missing %s binary %s (build it with the audit target)' % (engine, binaries[engine]))
            return 2
    shard_counts = tuple(int(part) for part in arguments.shards.split(',') if part) if arguments.shards else ()
    expected_bits = bit_lengths_of(arguments.hex)
    plan_directory = pathlib.Path(arguments.plan_dir)
    with plan_audit.private_verified_copy(plan_directory, expected_bits) as (verified, private_directory):
        git_commit = git_identity()
        record = {'record_type': 'enumeration_audit', 'hex_length': arguments.hex, 'bit_lengths': expected_bits,
                  'git_commit': git_commit, 'matrix': arguments.matrix, 'dump_nodes': arguments.dump_nodes,
                  'shard_counts': list(shard_counts),
                  'binaries': {engine: {'path': relative_to_repository(binaries[engine]),
                                        'sha256': sha256_of(binaries[engine])} for engine in engines},
                  'plan_source': relative_to_repository(plan_directory),
                  **plan_audit.verification_fields(verified, git_commit)}
        failures, summaries, tally = audit_hex_length(arguments.hex, binaries, private_directory, engines,
                                                      arguments.matrix, shard_counts, arguments.dump_nodes,
                                                      arguments.timeout, pathlib.Path(arguments.raw_dir))
        plan_audit.confirm_unchanged(private_directory, verified)
    record.update({'configurations': summaries, 'checks': tally, 'failures': failures,
                   'outcome': 'fail' if failures else 'pass'})
    record_path = pathlib.Path(arguments.record)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    with open(record_path, 'a', encoding='utf-8') as record_file:
        record_file.write(json.dumps(record) + '\n')
    for failure in failures:
        print('FAIL ' + failure)
    print('hex %d: %s; %d configurations, %d conservation checks, %d exhaustive checks, %d comparisons'
          % (arguments.hex, record['outcome'], len(summaries), tally['conservation'], tally['exhaustive'],
             tally['comparisons']))
    return 1 if failures else 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    subcommands = parser.add_subparsers(dest='command', required=True)
    run = subcommands.add_parser('run', help='audit one hex length')
    run.add_argument('--hex', type=int, required=True)
    run.add_argument('--engine', action='append', choices=['cpu', 'gpu'], help='default: both')
    run.add_argument('--plan-dir', required=True)
    run.add_argument('--matrix', choices=['base', 'full'], default='base',
                     help='base: default runs and shards; full adds resume, buffer, frontier and cut variants')
    run.add_argument('--shards', default=','.join(map(str, DEFAULT_SHARDS)), help='comma list of shard counts M')
    run.add_argument('--dump-nodes', action='store_true', help='also check the literal node lists (small lengths)')
    run.add_argument('--timeout', type=float, default=None, help='per process, seconds')
    run.add_argument('--cpu-binary', default=str(CPU_BINARY))
    run.add_argument('--gpu-binary', default=str(GPU_BINARY))
    run.add_argument('--record', default=str(RECORD_PATH))
    run.add_argument('--raw-dir', default=str(RAW_DIRECTORY))
    return parser


def main(argv=None):
    arguments = build_parser().parse_args(argv)
    try:
        return command_run(arguments)
    except plan_audit.PlanAuditError as error:
        print('plan not verified: %s' % error)
        return 2


if __name__ == '__main__':
    sys.exit(main())
