"""Completion records, shard merging and the speed benchmark for the GPU dual-lattice search.

The search is MuditAtrey's certified palindrome search
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs`, `dual_build`, `dual_pass`, `dual_pass_child`
and `prune_check` in engine/src/search.c). This module only drives our port (bin/tripal_dual_cuda) and, for the
benchmark, his engine; it adds no search logic.

Subcommands:
  run     run hex lengths on the GPU and append one JSONL completion record per (bit length, shard)
  merge   report, per bit length, whether all shards are complete, with counts summed as Python integers
  bench   time his engine (all cores) against the GPU on one hex length and print the speedup

A completion record is written only when the process exited 0 and every bit length of the hex length (4H-3 to 4H)
printed a `length` line with complete=1. Counts are Python integers throughout; an aggregate can pass 64 bits.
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

from experiments.dual_lattice import measure_growth

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXECUTABLE_SUFFIX = '.exe' if sys.platform == 'win32' else ''
GPU_BINARY = REPOSITORY_ROOT / 'bin' / ('tripal_dual_cuda' + EXECUTABLE_SUFFIX)
PATCHED_BINARY_RELATIVE = pathlib.Path('bin/reference/patched/engine/tripal')
DUAL_ROOT = REPOSITORY_ROOT / 'bin' / 'dual_lattice'
COMPLETIONS_PATH = DUAL_ROOT / 'completions.jsonl'
BENCH_PATH = DUAL_ROOT / 'bench.jsonl'
RAW_DIRECTORY = DUAL_ROOT / 'raw'
PLAN_DIRECTORY_ROOT = DUAL_ROOT / 'run_plans'
DEFAULT_CUT = None
BENCH_TIMEOUT_SECONDS = 600
WSL_DISTRIBUTION = measure_growth.WSL_DISTRIBUTION


class RunError(Exception):
    """A run that must not produce completion records."""


class MergeError(Exception):
    """Inconsistent completion records."""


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


@dataclasses.dataclass
class MergedLength:
    bit_length: int
    shard_total: int
    complete: bool
    missing_shards: list
    nodes: int
    prunes: int
    leaves: int
    hits: list
    cut: int


@dataclasses.dataclass
class BenchResult:
    hex_length: int
    reference_seconds: float
    gpu_seconds: float
    speedup: float
    counts_equal: bool
    skipped_bit_lengths: list
    compared_bit_lengths: list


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
        values = dict(field.split('=', 1) for field in fields[1:] if '=' in field)
        bit_length = int(values['B'])
        if bit_length in results:
            raise RunError('bit length %d printed twice' % bit_length)
        hit_text = values.get('hits', '')
        shard = None
        if 'shard' in values:
            shard = tuple(int(part) for part in values['shard'].split('/'))
        results[bit_length] = LengthCounts(
            bit_length, int(values['nodes']), int(values['prunes']), int(values['leaves']),
            tuple(int(hit) for hit in hit_text.split(',') if hit), values.get('complete') == '1',
            int(values['cut']) if 'cut' in values else None, shard)
    return results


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


def gpu_command(binary, hex_length, shard, plan_directory, device, cut):
    command = [str(binary), str(hex_length), str(hex_length), '--plan-dir', str(plan_directory)]
    if device is not None:
        command += ['--device', str(device)]
    if shard is not None:
        command += ['--shard', '%d/%d' % shard]
    if cut is not None:
        command += ['--cut', str(cut)]
    return command


def run_hex_length(command, hex_length, shard, plan_directory, completions_path, raw_path, identity=run_identity,
                   binary_path=GPU_BINARY, timeout=None):
    """Run one hex length; append its completion records only when it is fully and cleanly complete."""
    exit_code, text, _ = execute(command, raw_path, timeout)
    if exit_code != 0:
        raise RunError('exit code %d; no records written (output in %s)' % (exit_code, raw_path))
    lengths = parse_length_lines(text)
    expected = bit_lengths_of(hex_length)
    missing = [bits for bits in expected if bits not in lengths]
    unexpected = sorted(set(lengths) - set(expected))
    incomplete = [bits for bits in expected if bits in lengths and not lengths[bits].complete]
    if missing or unexpected or incomplete:
        raise RunError('hex %d not complete: missing %s unexpected %s incomplete %s; no records written'
                       % (hex_length, missing, unexpected, incomplete))
    shard_key, shard_total = shard if shard is not None else (0, 1)
    for counts in lengths.values():
        if counts.shard is not None and counts.shard != (shard_key, shard_total):
            raise RunError('length line reports shard %s, expected %d/%d' % (counts.shard, shard_key, shard_total))
    provenance = identity(binary_path, plan_directory, expected)
    records = []
    for bits in expected:
        counts = lengths[bits]
        records.append({'hex_length': hex_length, 'bit_length': bits, 'shard': shard_key,
                        'shard_total': shard_total, 'nodes': counts.nodes, 'prunes': counts.prunes,
                        'leaves': counts.leaves, 'hits': [str(hit) for hit in counts.hits], 'cut': counts.cut,
                        **provenance})
    completions_path.parent.mkdir(parents=True, exist_ok=True)
    with open(completions_path, 'a', encoding='utf-8') as completions_file:
        completions_file.write(''.join(json.dumps(entry) + '\n' for entry in records))
    return records


def read_records_text(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def merge_records(records):
    """Merge completion records into {bit_length: MergedLength}. Raises MergeError on contradictions."""
    shards = {}
    for entry in records:
        key = (entry['bit_length'], entry['shard_total'], entry['shard'])
        signature = (entry['nodes'], entry['prunes'], entry['leaves'], tuple(entry['hits']), entry['cut'])
        if key in shards and shards[key] != signature:
            raise MergeError('bit length %d shard %d/%d recorded twice with different counts: %s vs %s'
                             % (key[0], key[2], key[1], shards[key], signature))
        shards[key] = signature
    groups = {}
    for (bits, total, shard), signature in shards.items():
        groups.setdefault((bits, total), {})[shard] = signature
    merged = {}
    for (bits, total), by_shard in sorted(groups.items()):
        cuts = {signature[4] for signature in by_shard.values()}
        if len(cuts) > 1:
            raise MergeError('bit length %d: shards disagree on the cut: %s' % (bits, sorted(cuts, key=str)))
        missing = [shard for shard in range(total) if shard not in by_shard]
        hits = sorted({int(hit) for signature in by_shard.values() for hit in signature[3]})
        candidate = MergedLength(bits, total, not missing, missing, sum(s[0] for s in by_shard.values()),
                                 sum(s[1] for s in by_shard.values()), sum(s[2] for s in by_shard.values()),
                                 hits, cuts.pop())
        previous = merged.get(bits)
        if previous is None or (candidate.complete and not previous.complete):
            merged[bits] = candidate
        elif candidate.complete and previous.complete and (
                (candidate.nodes, candidate.prunes, candidate.leaves, candidate.hits)
                != (previous.nodes, previous.prunes, previous.leaves, previous.hits)):
            raise MergeError('bit length %d: complete runs with %d and %d shards disagree'
                             % (bits, previous.shard_total, total))
    return merged


def sieve_comparable(bit_length):
    """True when no power of ten lies in [2^(B-1), 2^B), so his mod 11 sieve and ours agree (see README)."""
    return len(str(2 ** (bit_length - 1))) == len(str(2 ** bit_length - 1))


def bench_hex(hex_length, reference, gpu, comparable=sieve_comparable):
    """Run both sides (each returns ({bit_length: LengthCounts}, seconds)). Counts must agree at every bit length;
    only where the mod 11 sieve rules differ (not comparable) may a difference stand, and it is reported."""
    reference_lengths, reference_seconds = reference()
    gpu_lengths, gpu_seconds = gpu()
    expected = bit_lengths_of(hex_length)
    for name, lengths in (('reference', reference_lengths), ('gpu', gpu_lengths)):
        bad = [bits for bits in expected if bits not in lengths or not lengths[bits].complete]
        if bad:
            raise BenchError('%s side missing or incomplete at bit lengths %s' % (name, bad))
    compared, skipped = [], []
    for bits in expected:
        left, right = reference_lengths[bits], gpu_lengths[bits]
        equal = (left.nodes, left.prunes, left.leaves, sorted(left.hits)) == (
            right.nodes, right.prunes, right.leaves, sorted(right.hits))
        if equal:
            compared.append(bits)
        elif comparable(bits):
            raise BenchError('count mismatch at B=%d: reference %s, gpu %s' % (bits, left, right))
        else:
            skipped.append(bits)   # his mod 11 sieve may legitimately differ here (see README)
    return BenchResult(hex_length, reference_seconds, gpu_seconds, reference_seconds / gpu_seconds, True,
                       skipped, compared)


def wsl_path(path):
    return subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'wslpath', '-a', pathlib.Path(path).as_posix()],
                          stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def kill_reference():
    """After a timeout killed wsl.exe, stop the Linux side so it cannot keep the CPU busy."""
    subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'pkill', '-f', 'engine/tripal hexdfs'], check=False)


def reference_command(hex_length, threads, plan_dump_directory=None):
    arguments = ['hexdfs', '--hex-from', str(hex_length), '--hex-to', str(hex_length), '--r5', '0',
                 '--threads', str(threads)]
    if plan_dump_directory is None:
        return measure_growth.binary_command(arguments)
    patched = wsl_path(REPOSITORY_ROOT / PATCHED_BINARY_RELATIVE) if platform.system() == 'Windows' \
        else str(REPOSITORY_ROOT / PATCHED_BINARY_RELATIVE)
    dump = (wsl_path(plan_dump_directory) if platform.system() == 'Windows' else str(plan_dump_directory)) + '/%d.plan'
    prefix = ['wsl', '-d', WSL_DISTRIBUTION, '--'] if platform.system() == 'Windows' else []
    return prefix + ['env', 'TP_DUAL=1', 'TP_PLANDUMP=' + dump, patched] + arguments


def timed_reference(hex_length, threads, timeout):
    """His engine in the certified configuration (TP_DUAL=1, --r5 0); returns ({B: counts}, wall seconds)."""
    records = execute(reference_command(hex_length, threads), RAW_DIRECTORY / ('bench_reference_%d.txt' % hex_length),
                      timeout, kill_reference)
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


def timed_gpu(hex_length, plan_directory, device, timeout):
    command = gpu_command(GPU_BINARY, hex_length, None, plan_directory, device, DEFAULT_CUT)
    exit_code, text, seconds = execute(command, RAW_DIRECTORY / ('bench_gpu_%d.txt' % hex_length), timeout)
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
        command = gpu_command(GPU_BINARY, hex_length, shard, plan_directory, arguments.device, arguments.cut)
        label = 'hex%d_shard%s' % (hex_length, '%d_of_%d' % shard if shard else 'all')
        try:
            written = run_hex_length(command, hex_length, shard, plan_directory, COMPLETIONS_PATH,
                                     RAW_DIRECTORY / ('run_%s.txt' % label), timeout=arguments.timeout)
        except RunError as error:
            print('hex %d: INCOMPLETE: %s' % (hex_length, error))
            status = 1
            continue
        print('hex %d: %d completion records (nodes %d)' % (hex_length, len(written),
                                                            sum(entry['nodes'] for entry in written)))
    return status


def command_merge(arguments):
    path = pathlib.Path(arguments.completions) if arguments.completions else COMPLETIONS_PATH
    records = read_records_text(path.read_text(encoding='utf-8'))
    try:
        merged = merge_records(records)
    except MergeError as error:
        print('ERROR: %s' % error)
        return 1
    total = 0
    for bits, entry in sorted(merged.items()):
        state = 'complete' if entry.complete else 'INCOMPLETE (missing shards %s of %d)' % (
            entry.missing_shards, entry.shard_total)
        print('B=%d shards=%d %s nodes=%d prunes=%d leaves=%d hits=%d cut=%s' % (
            bits, entry.shard_total, state, entry.nodes, entry.prunes, entry.leaves, len(entry.hits), entry.cut))
        if entry.complete:
            total += entry.nodes
    print('total nodes over complete bit lengths: %d' % total)
    return 0 if all(entry.complete for entry in merged.values()) else 1


def command_bench(arguments):
    hex_length = arguments.hex
    threads = arguments.threads or os.cpu_count()
    plan_directory = plan_directory_for(hex_length, arguments.plan_dir)
    if not list(plan_directory.glob('*.plan')):
        print('dumping plans for hex %d (not timed)' % hex_length)
        dump_plans(hex_length, threads, plan_directory, arguments.timeout)
    try:
        result = bench_hex(hex_length, lambda: timed_reference(hex_length, threads, arguments.timeout),
                           lambda: timed_gpu(hex_length, plan_directory, arguments.device, arguments.timeout))
    except (BenchError, RunError) as error:
        print('ERROR: %s' % error)
        return 1
    entry = dataclasses.asdict(result)
    entry.update({'reference_threads': threads, 'git_commit': git_identity()})
    BENCH_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(BENCH_PATH, 'a', encoding='utf-8') as bench_file:
        bench_file.write(json.dumps(entry) + '\n')
    print('hex %d: reference %.2f s (%d threads), gpu %.2f s, speedup %.2fx; counts equal on B=%s; skipped %s' % (
        hex_length, result.reference_seconds, threads, result.gpu_seconds, result.speedup,
        result.compared_bit_lengths, result.skipped_bit_lengths))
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
    merge.set_defaults(handler=command_merge)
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
