"""Write a Lean module certifying one hex length in proved frontier chunks.

For hex length H (bit lengths 4H-3 .. 4H) it reads the plan files (recording their SHA-256), takes each bit
length's expected node count from a counts file, sizes the work as ceil(nodes / rate / target) chunks, picks the
shallowest frontier depth whose frontier has at least 64 nodes per chunk (asking `lake exe bench frontiers`),
splits the frontier into equal index ranges, and writes:

* one `native_decide` theorem per chunk (`chunkClear ... = true`), or one `noHitsWithPlans` theorem for a bit
  length small enough for a single piece;
* a kernel-checked `BitLengthClear` theorem per bit length chaining `chunkClear_compose` into `chunkClear_sound`;
* `noTriPalindromeHex<H>` for `2^(4H-4) <= n < 2^(4H)`.

It also adds a `[[lean_lib]]` entry for the module to lakefile.toml. Build the module with
`timeout 1150 lake build TriPalHex<H>` under WSL. Chunk sizes assume subtrees of similar size; the target is kept
far below the 15-minute budget to absorb imbalance.

Task split: the levels from the frontier depth down to the split depth run serially on `Nat` in the main thread,
so by default each piece splits at its frontier depth plus 7 (for a single piece, the frontier with at least 64
nodes). Milestone 5 measured 17.1M nodes/s at split 16 against 12.0M at split 24 for a depth-9 frontier of bit
length 415. `--split` overrides this for every piece. Bit lengths with no usable frontier split at 24.

Counts file: lines `length B=<bits> nodes=<n> ...` (tripal_dual_cpu output) or completion JSON lines with
`bit_length` and `nodes` (shards are summed).

Usage (from lean/):
  python -B generate_chunks.py --hex 104 --plans PLAN_DIR --counts COUNTS --bench .lake/build/bin/bench
      [--rate 11000000] [--target 300] [--split DEPTH]
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess

import generate_plan_data

# Milestone 5 (WSL, 32 threads, other CI load on the box): the hex 104 chunk theorems ran at 11.4M nodes/s and
# bit length 415 and 472 samples at 12M to 19M, so 11M is the conservative end of the measured range.
DEFAULT_RATE = 11.0e6
# Split depth = frontier depth + SPLIT_OFFSET (see the module docstring); SPLIT_FALLBACK when there is no frontier.
SPLIT_OFFSET = 7
SPLIT_FALLBACK = 24


def read_counts(path):
    counts = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            match = re.match(r'length B=(\d+) nodes=(\d+)', line)
            if match:
                counts[int(match.group(1))] = int(match.group(2))
            elif line.startswith('{'):
                record = json.loads(line)
                if 'bit_length' in record:
                    counts[record['bit_length']] = counts.get(record['bit_length'], 0) + record['nodes']
    return counts


def frontier_sizes(bench, bits, plan_dir, max_depth, minimum):
    output = subprocess.run([bench, 'frontiers', str(bits), plan_dir, str(max_depth), str(minimum)],
                            capture_output=True,
                            text=True, check=True, timeout=600).stdout
    return {int(match.group(1)): int(match.group(2))
            for match in re.finditer(r'depth (\d+) frontier (\d+)', output)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--hex', type=int, required=True)
    parser.add_argument('--plans', required=True)
    parser.add_argument('--counts', required=True)
    parser.add_argument('--bench', required=True)
    parser.add_argument('--rate', type=float, default=DEFAULT_RATE,
                        help='nodes per second on all threads (default: milestone 5 measured chunk rate, 32 threads)')
    parser.add_argument('--target', type=float, default=300.0, help='seconds per chunk (well under 15 minutes)')
    parser.add_argument('--split', type=int, default=None,
                        help='task split depth for every piece (default: frontier depth + %d)' % SPLIT_OFFSET)
    arguments = parser.parse_args()

    hex_length = arguments.hex
    name = 'TriPalHex%d' % hex_length
    plan_name = 'planHex%d' % hex_length
    counts = read_counts(arguments.counts)
    first = 4 * hex_length - 3
    bit_lengths = list(range(first, first + 4))

    docs, cases, theorems, clear_names, pieces = [], [], [], [], []
    for bits in bit_lengths:
        path = os.path.join(arguments.plans, '%d.plan' % bits)
        with open(path, 'rb') as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        docs.append('* bits %d: `%s`, sha256 `%s`, expected nodes %d' % (bits, os.path.basename(path), digest,
                                                                         counts[bits]))
        cases.append('  | %d => %s' % (bits, generate_plan_data.lean_levels(generate_plan_data.parse(path))))

        nodes = counts[bits]
        chunks = max(1, math.ceil(nodes / arguments.rate / arguments.target))
        sizes = frontier_sizes(arguments.bench, bits, arguments.plans, 40, 64 * chunks)
        depth_max = (((bits + 3) // 4) + 1) // 2
        usable = [depth for depth, size in sorted(sizes.items()) if depth < depth_max - 1 and size >= 64 * chunks]
        if arguments.split is not None:
            split = arguments.split
        else:
            split = usable[0] + SPLIT_OFFSET if usable else SPLIT_FALLBACK
        clear = 'bitLengthClear%d' % bits
        clear_names.append(clear)
        if chunks == 1 or not usable:
            theorem = 'hex%dBits%d' % (hex_length, bits)
            pieces.append((theorem, '/-- Native: bit length %d in one piece (%d nodes expected). -/\n'
                           'theorem %s : noHitsWithPlans %s %d %d 1 = true := by native_decide\n'
                           % (bits, nodes, theorem, plan_name, split, bits)))
            theorems.append('theorem %s : BitLengthClear %d := noHitsWithPlans_single (by norm_num) %s\n'
                            % (clear, bits, theorem))
            continue
        depth = usable[0]
        size = math.ceil(sizes[depth] / chunks)
        names = []
        for index in range(chunks):
            start, stop = index * size, (index + 1) * size
            last = index == chunks - 1
            theorem = 'hex%dBits%dChunk%d' % (hex_length, bits, index)
            names.append((theorem, start, stop))
            pieces.append((theorem, '/-- Native: bit length %d, chunk %d of %d. -/\n'
                           'theorem %s : chunkClear (%s %d) %d %d %d %d %d %s = true := by native_decide\n'
                           % (bits, index, chunks, theorem, plan_name, bits, split, bits, depth, start,
                              0 if last else stop, 'true' if last else 'false')))
        chain = names[-1][0]
        for theorem, _, _ in reversed(names[:-1]):
            chain = 'chunkClear_compose (by norm_num) %s <| %s' % (theorem, chain)
        theorems.append('\n/-- Bit length %d: %d chunks of the %d-node depth-%d frontier (%d nodes expected). -/\n'
                        'theorem %s : BitLengthClear %d :=\n  chunkClear_sound <| %s\n'
                        % (bits, chunks, sizes[depth], depth, nodes, clear, bits, chain))

    cases_text = '\n'.join(cases)
    os.makedirs(name, exist_ok=True)
    plan_lines = (['import TriPalChecker.Search', '', '/-!',
                   '# Plans for hex %d (generated by `generate_chunks.py`; do not edit)' % hex_length, '',
                   'Untrusted hints. Source files:', ''] + docs +
                  ['-/', '', 'namespace TriPal', '', '/-- Plans for bit lengths %d to %d. -/' % (first, first + 3),
                   'def %s : Nat → List PlanLevel' % plan_name, cases_text, '  | _ => []', '', 'end TriPal', ''])
    with open(os.path.join(name, 'Plan.lean'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(plan_lines))
    modules = []
    for theorem, text in pieces:
        module = theorem[0].upper() + theorem[1:]
        modules.append(module)
        lines = ['import %s.Plan' % name, 'import TriPalProofs.ChunkSound', '',
                 '/-! TRUST BOUNDARY: one native computation (generated by `generate_chunks.py`; do not edit). -/',
                 '', 'namespace TriPal', '', 'set_option exponentiation.threshold 1024', '', text, 'end TriPal', '']
        with open(os.path.join(name, module + '.lean'), 'w', encoding='utf-8', newline='\n') as handle:
            handle.write('\n'.join(lines))
    body = ['import %s.%s' % (name, module) for module in modules]
    body += ['', '/-!',
             '# Hex %d (`2^%d <= n < 2^%d`) in proved chunks (generated by `generate_chunks.py`; do not edit)'
             % (hex_length, 4 * hex_length - 4, 4 * hex_length), '',
             'Each imported module holds one `native_decide` theorem (one chunk, or one small bit length), so Lake',
             'builds them in parallel and a stopped build resumes with only the missing chunks. Everything below',
             'is kernel-checked. Plans and their SHA-256 are in `%s/Plan.lean`.' % name, '-/', '',
             'namespace TriPal', '', 'set_option exponentiation.threshold 1024', '']
    body += theorems
    body += ['', 'theorem noTriPalindromeHex%d (n : ℕ) (h1 : 2 ^ %d ≤ n) (h2 : n < 2 ^ %d) :'
             % (hex_length, 4 * hex_length - 4, 4 * hex_length),
             '    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) := by',
             '  apply range_of_bitLengths (first := %d) (count := 4) (by norm_num) _ n (by simpa using h1)'
             ' (by simpa using h2)' % first,
             '  intro bits hlow hhigh', '  interval_cases bits']
    body += ['  · exact %s' % clear for clear in clear_names]
    body += ['', 'end TriPal', '']
    with open(name + '.lean', 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(body))

    with open('lakefile.toml', encoding='utf-8') as handle:
        lakefile = handle.read()
    if 'name = "%s"' % name not in lakefile:
        with open('lakefile.toml', 'a', encoding='utf-8', newline='\n') as handle:
            handle.write('\n# Generated by generate_chunks.py; build under WSL: `lake build %s`.\n'
                         '[[lean_lib]]\nname = "%s"\n' % (name, name))
    print('wrote %s.lean' % name)


if __name__ == '__main__':
    main()
