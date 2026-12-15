"""Measure and project growth of MuditAtrey's certified hexdfs search.

The engine is MuditAtrey's palindromes-2-10-16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT), built unchanged under
bin/reference/. This module only runs it (`hexdfs`), parses what it prints and
fits how the node count grows per hex digit.

Subcommands:
  run      measure hex lengths, append JSONL to bin/dual_lattice/growth.jsonl
  project  fit published per-length counts and project seconds for a target length
"""

import argparse
import csv
import dataclasses
import io
import json
import math
import os
import pathlib
import platform
import random
import re
import subprocess
import sys

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
BINARY_RELATIVE = pathlib.Path('bin/reference/palindromes-2-10-16/engine/tripal')
GROWTH_PATH = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'growth.jsonl'
RAW_DIRECTORY = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'raw'
# The WSL distribution that holds the reference build; override with DUAL_LATTICE_WSL_DISTRIBUTION.
WSL_DISTRIBUTION = os.environ.get('DUAL_LATTICE_WSL_DISTRIBUTION', 'Ubuntu-24.04')

ROW_PATTERN = re.compile(r'^\|\s*(\d+)\|\s*(\d+)\|(.*)$')
HIT_PATTERN = re.compile(r'^HIT\s+(\d+)\s*$')
INCOMPLETE_MARKERS = ('INCOMPLETE', 'TASK CAP EXCEEDED', 'node budget', 'inconsistent')


@dataclasses.dataclass
class LengthRecord:
    hex_length: int
    bit_length: int
    nodes: int
    prunes: int
    leaves: int
    hits: list
    seconds: float
    complete: bool


@dataclasses.dataclass
class GrowthFit:
    ratio_per_hex_digit: float
    low: float
    high: float


def parse_hexdfs_output(text, exit_code=0):
    """Parse hexdfs stdout into one record per printed bit length.

    HIT lines are printed before the table row of their bit length, so they
    attach to the next row. A row carrying an INCOMPLETE or TASK CAP marker, or
    any non-zero exit code, yields complete == False.
    """
    records = []
    pending_hits = []
    for line in text.splitlines():
        hit = HIT_PATTERN.match(line)
        if hit:
            pending_hits.append(int(hit.group(1)))
            continue
        row = ROW_PATTERN.match(line)
        if not row:
            continue
        hex_length, bit_length = int(row.group(1)), int(row.group(2))
        fields = [field.strip() for field in row.group(3).split('|')]
        flagged = any(marker in line for marker in INCOMPLETE_MARKERS)
        if len(fields) >= 5 and fields[0].isdigit() and not flagged:
            nodes, prunes, leaves = int(fields[0]), int(fields[1]), int(fields[2])
            seconds = float(fields[4])
        else:
            nodes = prunes = leaves = 0
            seconds = 0.0
            flagged = True
        records.append(LengthRecord(hex_length, bit_length, nodes, prunes, leaves,
                                    pending_hits, seconds, not flagged))
        pending_hits = []
    if exit_code != 0:
        for record in records:
            record.complete = False
    return records


def aggregate_by_hex(records):
    """Sum bit-length records into one record per hex length (bit_length is the largest)."""
    totals = {}
    for record in records:
        total = totals.get(record.hex_length)
        if total is None:
            totals[record.hex_length] = LengthRecord(
                record.hex_length, record.bit_length, record.nodes, record.prunes,
                record.leaves, list(record.hits), record.seconds, record.complete)
            continue
        total.bit_length = max(total.bit_length, record.bit_length)
        total.nodes += record.nodes
        total.prunes += record.prunes
        total.leaves += record.leaves
        total.hits.extend(record.hits)
        total.seconds += record.seconds
        total.complete = total.complete and record.complete
    return totals


def fit_growth(rows):
    """Least-squares fit of log2(nodes) against hex length; low/high are the extreme consecutive ratios."""
    points = sorted((hex_length, math.log2(nodes)) for hex_length, nodes in rows if nodes > 0)
    if len(points) < 2:
        raise ValueError('need at least two rows with positive node counts')
    count = len(points)
    mean_x = sum(x for x, _ in points) / count
    mean_y = sum(y for _, y in points) / count
    slope = (sum((x - mean_x) * (y - mean_y) for x, y in points)
             / sum((x - mean_x) ** 2 for x, _ in points))
    consecutive = [2.0 ** ((y2 - y1) / (x2 - x1))
                   for (x1, y1), (x2, y2) in zip(points, points[1:])]
    return GrowthFit(2.0 ** slope, min(consecutive), max(consecutive))


def project_seconds(fit, base_hex, base_seconds, target_hex, speedup):
    """Project seconds at target_hex from a base measurement: (central, low, high)."""
    steps = target_hex - base_hex

    def scaled(ratio):
        return base_seconds * ratio ** steps / speedup

    return scaled(fit.ratio_per_hex_digit), scaled(fit.low), scaled(fit.high)


def parse_published_rows(text):
    """Read (hex_digits, nodes) pairs from his results/per_length.csv, skipping empty counts."""
    rows = []
    for entry in csv.DictReader(io.StringIO(text)):
        nodes = int(entry['nodes'])
        if nodes > 0:
            rows.append((int(entry['hex_digits']), nodes))
    return rows


def published_base_seconds(text, hex_length):
    for entry in csv.DictReader(io.StringIO(text)):
        if int(entry['hex_digits']) == hex_length:
            return float(entry['seconds'])
    raise ValueError('hex length %d not in published CSV' % hex_length)


def choose_shards(count, total, seed):
    """Pick `count` distinct shards out of `total`, uniformly, from a seeded generator."""
    return sorted(random.Random(seed).sample(range(total), count))


def scale_estimate(value, sampled, total):
    """Scale a sum over `sampled` shards to all `total` shards."""
    return value * total // sampled


def binary_command(extra_arguments):
    """Command line that runs the reference binary with the certified configuration."""
    binary = REPOSITORY_ROOT / BINARY_RELATIVE
    if platform.system() == 'Windows':
        wsl_path = subprocess.run(
            ['wsl', '-d', WSL_DISTRIBUTION, '--', 'wslpath', '-a', binary.as_posix()],
            stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
        return ['wsl', '-d', WSL_DISTRIBUTION, '--', 'env', 'TP_DUAL=1',
                wsl_path] + extra_arguments
    return ['env', 'TP_DUAL=1', str(binary)] + extra_arguments


def run_hexdfs(hex_length, threads, shard, raw_path):
    """Run one hex length (optionally one shard), streaming stdout to raw_path; returns parsed records."""
    arguments = ['hexdfs', '--hex-from', str(hex_length), '--hex-to', str(hex_length),
                 '--r5', '0', '--threads', str(threads)]
    if shard is not None:
        arguments += ['--shard', '%d/%d' % shard]
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with open(raw_path, 'w', encoding='utf-8') as raw_file:
        exit_code = subprocess.run(binary_command(arguments), stdout=raw_file).returncode
    return parse_hexdfs_output(raw_path.read_text(encoding='utf-8', errors='replace'), exit_code)


def record_to_json(record, extra):
    entry = dataclasses.asdict(record)
    entry['hits'] = [str(hit) for hit in record.hits]
    entry.update(extra)
    return entry


def measure_length(hex_length, threads, sample, seed):
    """Measure one hex length; a shard sample yields a scaled estimate, never a completion."""
    if sample is None:
        records = run_hexdfs(hex_length, threads, None, RAW_DIRECTORY / ('%d.txt' % hex_length))
        total = aggregate_by_hex(records).get(hex_length)
        return None if total is None else record_to_json(total, {'estimate': False})
    sampled, total_shards = sample
    shards = choose_shards(sampled, total_shards, seed)
    sums = [0, 0, 0]
    seconds = 0.0
    hits = []
    bit_length = 4 * hex_length
    for shard in shards:
        raw = RAW_DIRECTORY / ('%d_shard%d_of_%d.txt' % (hex_length, shard, total_shards))
        total = aggregate_by_hex(run_hexdfs(hex_length, threads, (shard, total_shards), raw)).get(hex_length)
        if total is None:
            return None
        sums = [sums[0] + total.nodes, sums[1] + total.prunes, sums[2] + total.leaves]
        seconds += total.seconds
        hits.extend(total.hits)
    estimate = LengthRecord(hex_length, bit_length, *[scale_estimate(v, sampled, total_shards) for v in sums],
                            hits, seconds * total_shards / sampled, False)
    return record_to_json(estimate, {'estimate': True, 'shards': shards, 'shard_total': total_shards,
                                     'seed': seed})


def command_run(arguments):
    sample = None
    seed = None
    if arguments.shard_sample:
        sampled, total = (int(part) for part in arguments.shard_sample.split('/'))
        sample = (sampled, total)
        seed = arguments.seed if arguments.seed is not None else random.SystemRandom().randrange(2 ** 32)
        print('shard sample seed: %d' % seed)
    GROWTH_PATH.parent.mkdir(parents=True, exist_ok=True)
    for hex_length in range(arguments.hex_from, arguments.hex_to + 1):
        entry = measure_length(hex_length, arguments.threads, sample, seed)
        if entry is None:
            print('hex %d: no table row (see raw output)' % hex_length)
            continue
        with open(GROWTH_PATH, 'a', encoding='utf-8') as growth_file:
            growth_file.write(json.dumps(entry) + '\n')
        print('hex %d: nodes=%d complete=%s estimate=%s' % (
            hex_length, entry['nodes'], entry['complete'], entry['estimate']))
    return 0


def command_project(arguments):
    text = pathlib.Path(arguments.published).read_text(encoding='utf-8')
    rows = parse_published_rows(text)
    window = [row for row in rows if row[0] >= arguments.fit_from]
    fit = fit_growth(window)
    base_hex = max(hex_length for hex_length, _ in rows)
    base_seconds = published_base_seconds(text, base_hex)
    print('fit over hex %d-%d: ratio %.4f per hex digit (consecutive %.4f to %.4f)' % (
        window[0][0], window[-1][0], fit.ratio_per_hex_digit, fit.low, fit.high))
    print('base: hex %d took %.1f s' % (base_hex, base_seconds))
    print('%8s %8s %14s %14s %14s' % ('target', 'speedup', 'central_hours', 'low_hours', 'high_hours'))
    for target in arguments.target:
        for speedup in arguments.speedups:
            central, low, high = project_seconds(fit, base_hex, base_seconds, target, speedup)
            print('%8d %8g %14.2f %14.2f %14.2f' % (target, speedup, central / 3600, low / 3600, high / 3600))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='measure hex lengths with the reference binary')
    run.add_argument('--hex-from', type=int, required=True)
    run.add_argument('--hex-to', type=int, required=True)
    run.add_argument('--threads', type=int, default=1)
    run.add_argument('--shard-sample', help='N/M: run N random shards out of M and record a scaled estimate')
    run.add_argument('--seed', type=int, help='seed for the shard sample (printed when omitted)')
    run.set_defaults(handler=command_run)
    project = commands.add_parser('project', help='project seconds from published per-length counts')
    project.add_argument('--published', required=True)
    project.add_argument('--target', type=int, nargs='+', default=[128])
    project.add_argument('--speedups', type=float, nargs='+', default=[1.0])
    project.add_argument('--fit-from', type=int, default=116,
                         help='first hex length used in the fit (116 is where the dual-lattice certificate starts)')
    project.set_defaults(handler=command_project)
    return parser


def main(argv=None):
    arguments = build_parser().parse_args(argv)
    return arguments.handler(arguments)


if __name__ == '__main__':
    sys.exit(main())
