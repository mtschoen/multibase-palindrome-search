"""Sampled prune-oracle audit of one hex length: run the native sampled node dump, convert it, let the independent
prune oracle justify every emitted prune, and append the outcome to the enumeration audit record file.

The audited search is MuditAtrey's certified search for numbers palindromic in bases 2, 10 and 16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs`, `dual_pass` and `prune_check` in
engine/src/search.c) as ported to src/dual. This module adds no search logic and no oracle logic: it drives the audit
build (--sample-nodes, src/dual/depth_stats.h) and the oracle's own command line
(`python -B -m experiments.dual_lattice.prune_oracle convert|check`).

Usage:
  python -B -m experiments.dual_lattice.oracle_sample_audit run --hex H --plan-dir DIR [--engine gpu|cpu]
      [--seed S] [--sample-rates d=s,...] [--shards 2,3] [--exhaustive] [--brute-force-below BITS] [--timeout S]
      [--record PATH] [--negative-control]

The binary must report the working tree's source identity and no fault build (--negative-control inverts the
fault rule, as in enumeration_audit). The plans are verified and the runs read a private copy. Every shard count
in --shards also runs as M shard processes; each shard's dump is checked on its own, and the union of their node
lines must equal the unsharded run's (the sample depends only on seed, B, depth and lo). Every dump must complete
all four bit lengths of the hex length (the oracle's `native_dump.complete`), and each run records the SHA-256 of
the dump file's bytes next to the oracle's hash of its joined lines. --exhaustive emits every
node (--dump-nodes) instead of a sample. Exit 0 when the oracle passed every dump (or, with --negative-control,
refused one: an unjustified prune or an audit_mismatch, not a timeout or crash), 1 otherwise, 2 when refused before
running. Each invocation writes its dumps and converted files to a fresh directory under --output-dir.
"""

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import time

from experiments.dual_lattice import enumeration_audit as audit
from experiments.dual_lattice import plan_audit, source_identity
from experiments.dual_lattice.run_lengths import bit_lengths_of, git_identity, relative_to_repository, sha256_of

ORACLE_DIRECTORY = audit.AUDIT_ROOT / 'oracle'


def node_lines(text):
    return sorted(line.strip() for line in text.splitlines() if line.startswith('node '))


def emitted_counts(text):
    """{B: {d: emitted}} from the `sample` trailer lines."""
    counts = {}
    for line in text.splitlines():
        if line.startswith('sample '):
            values = dict(field.split('=', 1) for field in line.split()[1:])
            counts.setdefault(values['B'], {})[values['d']] = int(values['emitted'])
    return counts


def run_dump(binary, hex_length, plan_directory, emit_arguments, extra, raw_path, timeout):
    command = [str(binary), str(hex_length), str(hex_length), '--plan-dir', str(plan_directory), *emit_arguments,
               *extra]
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with open(raw_path, 'w', encoding='utf-8') as raw_file:
        try:
            exit_code = subprocess.run(command, stdout=raw_file, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            raise audit.AuditRunError('%s timed out after %s s' % (raw_path.name, timeout)) from None
    text = raw_path.read_text(encoding='utf-8')
    if audit.MISMATCH_MARKER in text or exit_code == 3:
        raise audit.AuditMismatchError('%s printed %s (exit %d)' % (raw_path.name, audit.MISMATCH_MARKER, exit_code))
    if exit_code != 0:
        raise audit.AuditRunError('%s exited %d' % (raw_path.name, exit_code))
    return text, round(time.perf_counter() - started, 3)


def oracle_check(raw_path, plan_directory, source, brute_force_below, oracle_audit_file, allow_empty=False):
    """Convert one dump and check it with the oracle's command line; returns a summary of the oracle's audit record.
    allow_empty is for shard dumps only: a shard may hold no subtree, and the union check covers it. The converted
    file is removed first, so a stale converted file from an earlier run can never be checked: when convert writes
    nothing (it could not parse the dump) the outcome is convert_failed and check does not run. A convert that wrote
    its output but reported problems (exit 1: an incomplete dump or a fault build) still gets checked, and the caller
    fails the dump on the non-zero convert_exit."""
    converted = raw_path.with_suffix('.jsonl')
    converted.unlink(missing_ok=True)
    convert = subprocess.run([sys.executable, '-B', '-m', 'experiments.dual_lattice.prune_oracle', 'convert',
                              '--native', str(raw_path), '--output', str(converted), '--source', source],
                             cwd=audit.REPOSITORY_ROOT, capture_output=True, text=True)
    base = {'source': source, 'convert_exit': convert.returncode, 'dump_file_sha256': sha256_of(raw_path),
            'convert_output': (convert.stdout + convert.stderr).strip()[-400:]}
    if not converted.exists():
        converted.unlink(missing_ok=True)
        return {**base, 'check_exit': None, 'outcome': 'convert_failed', 'counts': {}, 'complete': [],
                'native_dump': None, 'oracle_dump_sha256': None, 'completeness_problems': None,
                'nodes_sha256': None, 'check_tail': base['convert_output'].splitlines()[-1:]}
    command = [sys.executable, '-B', '-m', 'experiments.dual_lattice.prune_oracle', 'check', '--nodes',
               str(converted), '--plan-dir', str(plan_directory), '--audit-file', str(oracle_audit_file)]
    if brute_force_below:
        command += ['--brute-force-below', str(brute_force_below)]
    if allow_empty:
        command.append('--allow-empty')
    check = subprocess.run(command, cwd=audit.REPOSITORY_ROOT, capture_output=True, text=True)
    lines = oracle_audit_file.read_text(encoding='utf-8').splitlines() if oracle_audit_file.exists() else []
    record = json.loads(lines[-1]) if lines and check.returncode in (0, 1) else {}
    native_dump = record.get('native_dump') or {}
    return {**base, 'check_exit': check.returncode, 'native_dump': record.get('native_dump'),
            'oracle_dump_sha256': native_dump.get('dump_sha256'), 'complete': native_dump.get('complete') or [],
            'outcome': record.get('outcome', 'error'), 'counts': {key: value for key, value in
                                                                  record.get('counts', {}).items()
                                                                  if not isinstance(value, dict)},
            'completeness_problems': record.get('completeness_problems'),
            'nodes_sha256': record.get('nodes_sha256'),
            'check_tail': check.stdout.strip().splitlines()[-1:] or check.stderr.strip().splitlines()[-1:]}


def completion_failures(name, result, expected_bits):
    """`check` cannot know which bit lengths a dump should hold, so a dump cut after one length's sample-complete
    line passes it; every bit length of the hex length must be in the oracle's completed set."""
    missing = sorted(set(expected_bits) - set(result.get('complete') or []))
    if missing:
        return ['%s: the dump does not complete bit lengths %s (completed: %s)'
                % (name, missing, result.get('complete'))]
    return []


def negative_control_detected(failures, runs, mismatch):
    """A fault build is detected only by what the audit checks: an unjustified prune or an audit_mismatch, never by
    a timeout, a crash or an incomplete dump."""
    return bool(failures) and (mismatch or any(run.get('counts', {}).get('unjustified', 0) for run in runs))


def sample_audit(hex_length, binary, plan_directory, emit_arguments, shard_counts, brute_force_below, timeout,
                 output_directory, label):
    """Runs the dumps and the oracle in a fresh run directory under output_directory. Returns (failures, runs)."""
    failures, runs = [], []
    output_directory = pathlib.Path(tempfile.mkdtemp(prefix='hex%d_%s_' % (hex_length, label), dir=output_directory))
    oracle_audit_file = output_directory / 'oracle_audits.jsonl'
    whole_raw = output_directory / ('hex%d_%s.txt' % (hex_length, label))
    whole_text, seconds = run_dump(binary, hex_length, plan_directory, emit_arguments, [], whole_raw, timeout)
    whole_lines = node_lines(whole_text)
    jobs = [(label, whole_raw, whole_text, seconds)]
    for count in shard_counts:
        union = []
        for index in range(count):
            name = '%s_shard_%d_%d' % (label, index, count)
            raw = output_directory / ('hex%d_%s.txt' % (hex_length, name))
            text, seconds = run_dump(binary, hex_length, plan_directory, emit_arguments,
                                     ['--shard', '%d/%d' % (index, count)], raw, timeout)
            union += node_lines(text)
            jobs.append((name, raw, text, seconds))
        if sorted(union) != whole_lines:
            failures.append('%s: the node lines of %d shards differ from the unsharded run (%d vs %d lines)'
                            % (label, count, len(union), len(whole_lines)))
    for name, raw, text, seconds in jobs:
        result = oracle_check(raw, plan_directory, name, brute_force_below, oracle_audit_file,
                              allow_empty=name != label)
        result.update({'seconds': seconds, 'node_lines': len(node_lines(text)), 'emitted': emitted_counts(text),
                       'raw_output': relative_to_repository(raw)})
        runs.append(result)
        failures += completion_failures(name, result, bit_lengths_of(hex_length))
        if result['convert_exit'] != 0:
            failures.append('%s: convert exited %s (%s)' % (name, result['convert_exit'], result['convert_output']))
        if result['outcome'] != 'pass':
            failures.append('%s: oracle outcome %s (%s)' % (name, result['outcome'], result['check_tail']))
    return failures, runs


def command_run(arguments):
    binary = pathlib.Path(arguments.binary or (audit.GPU_BINARY if arguments.engine == 'gpu' else audit.CPU_BINARY))
    if not binary.exists():
        print('missing binary %s (build it with the audit target)' % binary)
        return 2
    try:
        identity = audit.query_build_identity(binary)
    except (audit.AuditRunError, OSError, subprocess.TimeoutExpired) as error:
        print('REFUSED %s' % error)
        return 2
    expected = source_identity.source_identity(arguments.engine)
    refusals = audit.build_identity_failures(arguments.engine, identity, expected, arguments.negative_control)
    if refusals:
        for refusal in refusals:
            print('REFUSED ' + refusal)
        return 2
    if arguments.exhaustive:
        emit_arguments = ['--dump-nodes']
    else:
        emit_arguments = ['--sample-nodes', str(arguments.seed)]
        if arguments.sample_rates:
            emit_arguments += ['--sample-rates', arguments.sample_rates]
    shard_counts = tuple(int(part) for part in arguments.shards.split(',') if part) if arguments.shards else ()
    if shard_counts and arguments.engine != 'gpu':
        print('--shards needs --engine gpu')
        return 2
    output_directory = pathlib.Path(arguments.output_dir)
    output_directory.mkdir(parents=True, exist_ok=True)
    expected_bits = bit_lengths_of(arguments.hex)
    plan_directory = pathlib.Path(arguments.plan_dir)
    with plan_audit.private_verified_copy(plan_directory, expected_bits) as (verified, private_directory):
        git_commit = git_identity()
        record = {'record_type': 'oracle_sample_audit', 'hex_length': arguments.hex, 'bit_lengths': expected_bits,
                  'git_commit': git_commit, 'engine': arguments.engine, 'emit_arguments': emit_arguments,
                  'shard_counts': list(shard_counts), 'negative_control': arguments.negative_control,
                  'binary': {'path': relative_to_repository(binary), 'sha256': sha256_of(binary)},
                  'build_identity': {'source': identity[0], 'fault': identity[1], 'working_tree_source': expected},
                  'plan_source': relative_to_repository(plan_directory),
                  **plan_audit.verification_fields(verified, git_commit)}
        try:
            failures, runs = sample_audit(arguments.hex, binary, private_directory, emit_arguments, shard_counts,
                                          arguments.brute_force_below, arguments.timeout, output_directory,
                                          arguments.engine)
        except audit.AuditRunError as error:
            failures, runs = [str(error)], []
            mismatch = isinstance(error, audit.AuditMismatchError)
        else:
            mismatch = False
        plan_audit.confirm_unchanged(private_directory, verified)
    if arguments.negative_control:
        detected = negative_control_detected(failures, runs, mismatch)
        outcome = 'negative_control_detected' if detected else 'negative_control_missed'
    else:
        outcome = 'fail' if failures else 'pass'
    record.update({'runs': runs, 'failures': failures, 'outcome': outcome})
    record_path = pathlib.Path(arguments.record)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    with open(record_path, 'a', encoding='utf-8') as record_file:
        record_file.write(json.dumps(record) + '\n')
    for failure in failures:
        print('FAIL ' + failure)
    checked = sum(run['counts'].get('justified', 0) + run['counts'].get('unjustified', 0) for run in runs)
    print('hex %d: %s; %d dumps, %d prunes checked by the oracle' % (arguments.hex, outcome, len(runs), checked))
    return 0 if outcome in ('pass', 'negative_control_detected') else 1


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    subcommands = parser.add_subparsers(dest='command', required=True)
    run = subcommands.add_parser('run', help='sampled oracle audit of one hex length')
    run.add_argument('--hex', type=int, required=True)
    run.add_argument('--plan-dir', required=True)
    run.add_argument('--engine', choices=['gpu', 'cpu'], default='gpu')
    run.add_argument('--binary', help='default: the audit build of the engine')
    run.add_argument('--seed', type=int, default=1)
    run.add_argument('--sample-rates', help='d=s,... (default in the binary: s = 0 for d <= 8, 16 deeper)')
    run.add_argument('--shards', default='', help='comma list of shard counts M, each also run as M shards')
    run.add_argument('--exhaustive', action='store_true', help='emit every node instead of a sample')
    run.add_argument('--brute-force-below', type=int, default=None, metavar='BITS')
    run.add_argument('--timeout', type=float, default=None, help='per process, seconds')
    run.add_argument('--negative-control', action='store_true',
                     help='the binary is a TEST ONLY fault build; the oracle must refuse a dump')
    run.add_argument('--output-dir', default=str(ORACLE_DIRECTORY))
    run.add_argument('--record', default=str(audit.RECORD_PATH))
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
