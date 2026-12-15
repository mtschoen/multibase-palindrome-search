"""Completion records, shard merging and the speed benchmark for the GPU dual-lattice search.

The search is MuditAtrey's certified palindrome search
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs`, `dual_build`, `dual_pass`, `dual_pass_child`
and `prune_check` in engine/src/search.c). This module only drives our port (bin/tripal_dual_cuda) and, for the
benchmark, his engine; it adds no search logic.

Subcommands:
  run     run hex lengths on the GPU and append one JSONL completion record per (bit length, shard)
  merge   report, per bit length, whether all shards are complete, with counts summed as Python integers; refuses
          records without a verified plan hash and shards of one bit length whose plan hashes differ;
          --hex-from/--hex-to restrict it to a range of hex lengths
  audit-plans  verify the stored plans of earlier runs and append the outcome to a sidecar (plan_audits.jsonl)
  bench   time his engine (all cores) against the GPU on one hex length and print the speedup

A completion record is written only when every plan was verified (plan_audit.py, in-process, on the bytes that are
hashed) before the search started, the process exited 0, the plans are byte-identical after the run, and every bit
length of the hex length (4H-3 to 4H) printed a `length` line with complete=1 and certified=1. The record keeps the
frontier (frontier_depth, frontier_total) that the shards of a sharded run partition. Counts are Python integers
throughout; an aggregate can pass 64 bits.
"""

import argparse
import dataclasses
import hashlib
import json
import os
import pathlib
import platform
import re
import subprocess
import sys
import time

from experiments.dual_lattice import measure_growth, plan_audit
from experiments.dual_lattice.completion_merge import MergeError, merge_records

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXECUTABLE_SUFFIX = '.exe' if sys.platform == 'win32' else ''
GPU_BINARY = REPOSITORY_ROOT / 'bin' / ('tripal_dual_cuda' + EXECUTABLE_SUFFIX)
PATCHED_BINARY_RELATIVE = pathlib.Path('bin/reference/patched/engine/tripal')
DUAL_ROOT = REPOSITORY_ROOT / 'bin' / 'dual_lattice'
COMPLETIONS_PATH = DUAL_ROOT / 'completions.jsonl'
BENCH_PATH = DUAL_ROOT / 'bench.jsonl'
PLAN_AUDITS_PATH = DUAL_ROOT / 'plan_audits.jsonl'
RAW_DIRECTORY = DUAL_ROOT / 'raw'
PLAN_DIRECTORY_ROOT = DUAL_ROOT / 'run_plans'
DEFAULT_CUT = None
BENCH_TIMEOUT_SECONDS = 600
WSL_DISTRIBUTION = measure_growth.WSL_DISTRIBUTION


class RunError(Exception):
    """A run that must not produce completion records."""


class BenchError(Exception):
    """A benchmark whose two sides cannot be compared."""


@dataclasses.dataclass
class LengthCounts:
    bit_length: int
    nodes: int
    prunes: int
    leaves: int
    hits: tuple
    complete: bool
    cut: int = None
    shard: tuple = None
    frontier_depth: int = None
    frontier_total: int = None
    certified: bool = False


@dataclasses.dataclass
class BenchResult:
    hex_length: int
    reference_seconds: float
    gpu_seconds: float
    speedup: float
    counts_equal: bool
    sieve_off_bit_lengths: list
    compared_bit_lengths: list   # every bit length of the hex length


def bit_lengths_of(hex_length):
    return list(range(4 * hex_length - 3, 4 * hex_length + 1))


def parse_length_lines(text):
    """Parse `length B=... complete=...` lines into {bit_length: LengthCounts}; HIT lines are ignored because the
    length line carries the hit list. A repeated bit length is an error."""
    results = {}
    for line in text.splitlines():
        fields = line.split()
        if not fields or fields[0] != 'length':
            continue
        try:
            counts = parse_length_line(fields)
        except (KeyError, ValueError) as error:
            raise RunError('malformed length line %r (%s)' % (line, error))
        if counts.bit_length in results:
            raise RunError('bit length %d printed twice' % counts.bit_length)
        results[counts.bit_length] = counts
    return results


def parse_length_line(fields):
    values = dict(field.split('=', 1) for field in fields[1:] if '=' in field)
    hit_text = values.get('hits', '')
    shard = None
    if 'shard' in values:
        shard = tuple(int(part) for part in values['shard'].split('/'))
    return LengthCounts(
        int(values['B']), int(values['nodes']), int(values['prunes']), int(values['leaves']),
        tuple(int(hit) for hit in hit_text.split(',') if hit), values.get('complete') == '1',
        int(values['cut']) if 'cut' in values else None, shard,
        int(values['frontier_depth']) if 'frontier_depth' in values else None,
        int(values['frontier_total']) if 'frontier_total' in values else None, values.get('certified') == '1')


def execute(command, raw_path, timeout, on_timeout=None):
    """Run a command with stdout streamed to raw_path (never a pipe); returns (exit_code, text, seconds)."""
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with open(raw_path, 'w', encoding='utf-8') as raw_file:
        try:
            exit_code = subprocess.run(command, stdout=raw_file, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            if on_timeout:
                on_timeout()
            raise RunError('timed out after %s s: %s' % (timeout, ' '.join(map(str, command[:4]))))
    seconds = time.perf_counter() - started
    return exit_code, raw_path.read_text(encoding='utf-8', errors='replace'), seconds


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def relative_to_repository(path):
    try:
        return pathlib.Path(path).resolve().relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return pathlib.Path(path).as_posix()


def git_identity():
    def git(*arguments):
        return subprocess.run(['git', *arguments], cwd=REPOSITORY_ROOT, stdout=subprocess.PIPE, text=True,
                              check=True).stdout.strip()
    try:
        commit = git('rev-parse', 'HEAD')
        return commit + ('+dirty' if git('status', '--porcelain', '--untracked-files=no') else '')
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def run_identity(binary_path, plan_directory, bit_lengths):
    """Where a completion came from: the commit, the exact binary and the exact plans."""
    plan_hashes = {}
    for bits in bit_lengths:
        plan = pathlib.Path(plan_directory) / ('%d.plan' % bits)
        plan_hashes[str(bits)] = sha256_of(plan) if plan.exists() else None
    return {'git_commit': git_identity(), 'binary_sha256': sha256_of(binary_path),
            'plan_source': relative_to_repository(plan_directory), 'plan_sha256': plan_hashes}


def gpu_command(binary, hex_length, shard, plan_directory, device, cut, sieve=True):
    command = [str(binary), str(hex_length), str(hex_length), '--plan-dir', str(plan_directory)]
    if not sieve:
        command.append('--no-mod11')
    if device is not None:
        command += ['--device', str(device)]
    if shard is not None:
        command += ['--shard', '%d/%d' % shard]
    if cut is not None:
        command += ['--cut', str(cut)]
    return command


def run_hex_length(command_builder, hex_length, shard, plan_directory, completions_path, raw_path,
                   identity=run_identity, binary_path=GPU_BINARY, timeout=None):
    """Run one hex length; append its completion records only when it is fully and cleanly complete.

    The plans are verified (cached ones too) and the search runs from a private copy of the verified bytes:
    command_builder(private_plan_directory) returns the command, so the verified files and the --plan-dir the
    search reads cannot diverge. The copy is re-hashed after the run."""
    expected = bit_lengths_of(hex_length)
    try:
        with plan_audit.private_verified_copy(plan_directory, expected) as (verified, private_directory):
            provenance = identity(binary_path, plan_directory, expected)   # snapshot before the run
            provenance.update(plan_audit.verification_fields(verified, provenance['git_commit']))
            provenance['plan_sha256'] = provenance['verified_plan_sha256']
            exit_code, text, _ = execute(command_builder(private_directory), raw_path, timeout)
            plan_audit.confirm_unchanged(private_directory, verified)
    except plan_audit.PlanAuditError as error:
        raise RunError('plan not verified or changed, no records written: %s' % error)
    if exit_code != 0:
        raise RunError('exit code %d; no records written (output in %s)' % (exit_code, raw_path))
    lengths = parse_length_lines(text)
    missing = [bits for bits in expected if bits not in lengths]
    unexpected = sorted(set(lengths) - set(expected))
    incomplete = [bits for bits in expected if bits in lengths and not lengths[bits].complete]
    if missing or unexpected or incomplete:
        raise RunError('hex %d not complete: missing %s unexpected %s incomplete %s; no records written'
                       % (hex_length, missing, unexpected, incomplete))
    uncertified = [bits for bits in expected if not lengths[bits].certified or lengths[bits].frontier_total is None
                   or lengths[bits].frontier_depth is None]
    if uncertified:
        raise RunError('hex %d: bit lengths %s did not print certified=1 with their frontier; no records written'
                       % (hex_length, uncertified))
    shard_key, shard_total = shard if shard is not None else (0, 1)
    for counts in lengths.values():
        if shard is not None and counts.shard != shard:
            raise RunError('B=%d: length line reports shard %s, expected %d/%d (a sharded run must say so)'
                           % (counts.bit_length, counts.shard, shard_key, shard_total))
        if shard is None and counts.shard not in (None, (0, 1)):
            raise RunError('B=%d: unsharded run printed shard %s' % (counts.bit_length, counts.shard))
    records = []
    for bits in expected:
        counts = lengths[bits]
        records.append({'hex_length': hex_length, 'bit_length': bits, 'shard': shard_key,
                        'shard_total': shard_total, 'nodes': counts.nodes, 'prunes': counts.prunes,
                        'leaves': counts.leaves, 'hits': [str(hit) for hit in counts.hits], 'cut': counts.cut,
                        'frontier_depth': counts.frontier_depth, 'frontier_total': counts.frontier_total,
                        **provenance})
    completions_path.parent.mkdir(parents=True, exist_ok=True)
    with open(completions_path, 'a', encoding='utf-8') as completions_file:
        completions_file.write(''.join(json.dumps(entry) + '\n' for entry in records))
    return records


def read_records_text(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def sieve_comparable(bit_length):
    """True when no power of ten lies in [2^(B-1), 2^B), so his mod 11 sieve and ours agree (see README)."""
    return len(str(2 ** (bit_length - 1))) == len(str(2 ** bit_length - 1))


def counts_signature(counts):
    return counts.nodes, counts.prunes, counts.leaves, sorted(counts.hits)


def check_complete(name, lengths, expected):
    bad = [bits for bits in expected if bits not in lengths or not lengths[bits].complete]
    if bad:
        raise BenchError('%s side missing or incomplete at bit lengths %s' % (name, bad))


def bench_hex(hex_length, reference, gpu, reference_no_sieve=None, gpu_no_sieve=None, comparable=sieve_comparable):
    """Time both sides with the production mod 11 sieve (each callable returns ({bit_length: LengthCounts},
    seconds)). Counts must agree at every bit length. Where the sieve-on counts differ at a bit length whose range
    holds a power of ten (his sieve and ours legitimately differ there, see README), that bit length is compared
    again with the sieve off on both sides (untimed); any other difference is an error."""
    reference_lengths, reference_seconds = reference()
    gpu_lengths, gpu_seconds = gpu()
    expected = bit_lengths_of(hex_length)
    check_complete('reference', reference_lengths, expected)
    check_complete('gpu', gpu_lengths, expected)
    differing = [bits for bits in expected if counts_signature(reference_lengths[bits]) != counts_signature(gpu_lengths[bits])]
    unexplained = [bits for bits in differing if comparable(bits)]
    if unexplained:
        bits = unexplained[0]
        raise BenchError('count mismatch at B=%d: reference %s, gpu %s' % (bits, reference_lengths[bits], gpu_lengths[bits]))
    if differing:
        if reference_no_sieve is None or gpu_no_sieve is None:
            raise BenchError('sieve-on counts differ at B=%s and no sieve-off comparison was supplied' % differing)
        reference_off, _ = reference_no_sieve()
        gpu_off, _ = gpu_no_sieve()
        check_complete('reference (sieve off)', reference_off, expected)
        check_complete('gpu (sieve off)', gpu_off, expected)
        for bits in differing:
            if counts_signature(reference_off[bits]) != counts_signature(gpu_off[bits]):
                raise BenchError('count mismatch at B=%d with the sieve off: reference %s, gpu %s'
                                 % (bits, reference_off[bits], gpu_off[bits]))
    return BenchResult(hex_length, reference_seconds, gpu_seconds, reference_seconds / gpu_seconds, True,
                       differing, expected)


def wsl_path(path):
    return subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'wslpath', '-a', pathlib.Path(path).as_posix()],
                          stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def kill_reference():
    """After a timeout killed wsl.exe, stop the Linux side so it cannot keep the CPU busy."""
    subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'pkill', '-f', 'engine/tripal hexdfs'], check=False)


def reference_command(hex_length, threads, plan_dump_directory=None, sieve=True):
    arguments = ['hexdfs', '--hex-from', str(hex_length), '--hex-to', str(hex_length), '--r5', '0',
                 '--threads', str(threads)]
    if plan_dump_directory is None:
        command = measure_growth.binary_command(arguments)
        if not sieve:
            command.insert(command.index('TP_DUAL=1') + 1, 'TP_NOMOD11=1')
        return command
    patched = wsl_path(REPOSITORY_ROOT / PATCHED_BINARY_RELATIVE) if platform.system() == 'Windows' \
        else str(REPOSITORY_ROOT / PATCHED_BINARY_RELATIVE)
    dump = (wsl_path(plan_dump_directory) if platform.system() == 'Windows' else str(plan_dump_directory)) + '/%d.plan'
    prefix = ['wsl', '-d', WSL_DISTRIBUTION, '--'] if platform.system() == 'Windows' else []
    return prefix + ['env', 'TP_DUAL=1', 'TP_PLANDUMP=' + dump, patched] + arguments


def timed_reference(hex_length, threads, timeout, sieve=True):
    """His engine in the certified configuration (TP_DUAL=1, --r5 0); returns ({B: counts}, wall seconds)."""
    name = 'bench_reference_%d%s.txt' % (hex_length, '' if sieve else '_nosieve')
    records = execute(reference_command(hex_length, threads, sieve=sieve), RAW_DIRECTORY / name, timeout,
                      kill_reference)
    exit_code, text, seconds = records
    parsed = measure_growth.parse_hexdfs_output(text, exit_code)
    if exit_code != 0 or not parsed:
        raise BenchError('reference run failed with exit code %d' % exit_code)
    return {record.bit_length: LengthCounts(record.bit_length, record.nodes, record.prunes, record.leaves,
                                            tuple(record.hits), record.complete) for record in parsed}, seconds


def dump_plans(hex_length, threads, plan_directory, timeout):
    """Dump the dual windows with the patched reference build; not part of any timing."""
    plan_directory.mkdir(parents=True, exist_ok=True)
    for stale in plan_directory.glob('*.plan'):
        stale.unlink()
    exit_code, _, _ = execute(reference_command(hex_length, threads, plan_directory),
                              RAW_DIRECTORY / ('plan_dump_%d.txt' % hex_length), timeout, kill_reference)
    if exit_code != 0 or not list(plan_directory.glob('*.plan')):
        raise RunError('plan dump for hex %d failed (exit %d)' % (hex_length, exit_code))


def timed_gpu(hex_length, plan_directory, device, timeout, sieve=True):
    command = gpu_command(GPU_BINARY, hex_length, None, plan_directory, device, DEFAULT_CUT, sieve)
    name = 'bench_gpu_%d%s.txt' % (hex_length, '' if sieve else '_nosieve')
    exit_code, text, seconds = execute(command, RAW_DIRECTORY / name, timeout)
    if exit_code != 0:
        raise BenchError('gpu run failed with exit code %d' % exit_code)
    return parse_length_lines(text), seconds


def plan_directory_for(hex_length, override):
    return pathlib.Path(override) if override else PLAN_DIRECTORY_ROOT / str(hex_length)


def command_run(arguments):
    shard = None
    if arguments.shard:
        shard = tuple(int(part) for part in arguments.shard.split('/'))
        if not 0 <= shard[0] < shard[1]:
            print('invalid --shard %s' % arguments.shard)
            return 2
    status = 0
    for hex_length in range(arguments.hex_from, arguments.hex_to + 1):
        plan_directory = plan_directory_for(hex_length, arguments.plan_dir)
        if arguments.dump_plans and not list(plan_directory.glob('*.plan')):
            dump_plans(hex_length, os.cpu_count(), plan_directory, arguments.timeout)
        def command(private_directory, hex_length=hex_length):
            return gpu_command(GPU_BINARY, hex_length, shard, private_directory, arguments.device, arguments.cut)

        label = 'hex%d_shard%s' % (hex_length, '%d_of_%d' % shard if shard else 'all')
        try:
            written = run_hex_length(command, hex_length, shard, plan_directory, COMPLETIONS_PATH,
                                     RAW_DIRECTORY / ('run_%s.txt' % label), binary_path=GPU_BINARY,
                                     timeout=arguments.timeout)
        except RunError as error:
            print('hex %d: INCOMPLETE: %s' % (hex_length, error))
            status = 1
            continue
        print('hex %d: %d completion records (nodes %d)' % (hex_length, len(written),
                                                            sum(entry['nodes'] for entry in written)))
    return status


def read_optional_records(path):
    return read_records_text(path.read_text(encoding='utf-8')) if path.exists() else []


def in_hex_range(entry, hex_from, hex_to):
    """True when the record's hex length lies in [hex_from, hex_to]; a missing bound does not restrict."""
    return (hex_from is None or entry['hex_length'] >= hex_from) and (hex_to is None or entry['hex_length'] <= hex_to)


def command_merge(arguments):
    path = pathlib.Path(arguments.completions) if arguments.completions else COMPLETIONS_PATH
    audits_path = pathlib.Path(arguments.audits) if arguments.audits else path.with_name(PLAN_AUDITS_PATH.name)
    records = [entry for entry in read_records_text(path.read_text(encoding='utf-8'))
               if in_hex_range(entry, arguments.hex_from, arguments.hex_to)]
    try:
        merged = merge_records(records, read_optional_records(audits_path))
    except MergeError as error:
        print('ERROR: %s' % error)
        return 1
    total = 0
    for bits, entry in sorted(merged.items()):
        state = 'complete' if entry.complete else 'INCOMPLETE (missing shards %s of %d)' % (
            entry.missing_shards, entry.shard_total)
        print('B=%d shards=%d %s nodes=%d prunes=%d leaves=%d hits=%d cut=%s verification=%s verifier_commits=%s' % (
            bits, entry.shard_total, state, entry.nodes, entry.prunes, entry.leaves, len(entry.hits), entry.cut,
            entry.verification, ','.join(entry.verifier_commits)))
        if entry.complete:
            total += entry.nodes
    print('total nodes over complete bit lengths: %d' % total)
    return 0 if all(entry.complete for entry in merged.values()) else 1


def command_audit_plans(arguments):
    """Verify stored plans and append one audit record per bit length to the sidecar; completions stay untouched."""
    audits_path = pathlib.Path(arguments.audits) if arguments.audits else PLAN_AUDITS_PATH
    commit = git_identity()
    records = []
    for hex_length in range(arguments.hex_from, arguments.hex_to + 1):
        plan_directory = plan_directory_for(hex_length, arguments.plan_dir)
        records += plan_audit.audit_hex_length(plan_directory, hex_length, bit_lengths_of(hex_length), commit)
    audits_path.parent.mkdir(parents=True, exist_ok=True)
    with open(audits_path, 'a', encoding='utf-8') as audits_file:
        audits_file.write(''.join(json.dumps(entry) + '\n' for entry in records))
    failed = [entry['bit_length'] for entry in records if not entry['verified']]
    for entry in records:
        print('B=%d: %s' % (entry['bit_length'], 'verified ' + entry['verified_plan_sha256'] if entry['verified']
                            else 'FAILED ' + entry['error']))
    return 1 if failed else 0


def command_bench(arguments):
    hex_length = arguments.hex
    threads = arguments.threads or os.cpu_count()
    plan_directory = plan_directory_for(hex_length, arguments.plan_dir)
    if not list(plan_directory.glob('*.plan')):
        print('dumping plans for hex %d (not timed)' % hex_length)
        dump_plans(hex_length, threads, plan_directory, arguments.timeout)
    try:
        with plan_audit.private_verified_copy(plan_directory, bit_lengths_of(hex_length)) as (verified, private):
            result = bench_hex(
                hex_length, lambda: timed_reference(hex_length, threads, arguments.timeout),
                lambda: timed_gpu(hex_length, private, arguments.device, arguments.timeout),
                lambda: timed_reference(hex_length, threads, arguments.timeout, sieve=False),
                lambda: timed_gpu(hex_length, private, arguments.device, arguments.timeout, sieve=False))
            plan_audit.confirm_unchanged(private, verified)
    except (BenchError, RunError, plan_audit.PlanAuditError) as error:
        print('ERROR: %s' % error)
        return 1
    entry = dataclasses.asdict(result)
    entry.update({'reference_threads': threads, 'git_commit': git_identity()})
    BENCH_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(BENCH_PATH, 'a', encoding='utf-8') as bench_file:
        bench_file.write(json.dumps(entry) + '\n')
    print('hex %d: reference %.2f s (%d threads), gpu %.2f s, speedup %.2fx; counts equal on B=%s; sieve-off comparison needed at %s' % (
        hex_length, result.reference_seconds, threads, result.gpu_seconds, result.speedup,
        result.compared_bit_lengths, result.sieve_off_bit_lengths))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='run hex lengths on the GPU and record completions')
    run.add_argument('--hex-from', type=int, required=True)
    run.add_argument('--hex-to', type=int, required=True)
    run.add_argument('--device', type=int)
    run.add_argument('--shard', help='K/M')
    run.add_argument('--cut', type=int)
    run.add_argument('--plan-dir', help='plan directory (default bin/dual_lattice/run_plans/<hex>)')
    run.add_argument('--dump-plans', action='store_true', help='dump missing plans with the patched reference build')
    run.add_argument('--timeout', type=float, help='seconds allowed per process')
    run.set_defaults(handler=command_run)
    merge = commands.add_parser('merge', help='sum shard records per bit length')
    merge.add_argument('--completions', help='JSONL file (default bin/dual_lattice/completions.jsonl)')
    merge.add_argument('--audits', help='plan audit JSONL (default plan_audits.jsonl beside the completions file)')
    merge.add_argument('--hex-from', type=int, help='merge only records of hex lengths from this one')
    merge.add_argument('--hex-to', type=int, help='merge only records of hex lengths up to this one')
    merge.set_defaults(handler=command_merge)
    audit = commands.add_parser('audit-plans', help='verify stored plans of earlier runs, append to a sidecar')
    audit.add_argument('--hex-from', type=int, required=True)
    audit.add_argument('--hex-to', type=int, required=True)
    audit.add_argument('--plan-dir', help='plan directory (default bin/dual_lattice/run_plans/<hex>)')
    audit.add_argument('--audits', help='sidecar JSONL (default bin/dual_lattice/plan_audits.jsonl)')
    audit.set_defaults(handler=command_audit_plans)
    bench = commands.add_parser('bench', help='time his engine against the GPU on one hex length')
    bench.add_argument('--hex', type=int, required=True)
    bench.add_argument('--device', type=int)
    bench.add_argument('--threads', type=int, help='reference threads (default all cores)')
    bench.add_argument('--plan-dir')
    bench.add_argument('--timeout', type=float, default=BENCH_TIMEOUT_SECONDS, help='seconds allowed per process')
    bench.set_defaults(handler=command_bench)
    return parser


def main(argv=None):
    arguments = build_parser().parse_args(argv)
    return arguments.handler(arguments)


if __name__ == '__main__':
    sys.exit(main())
