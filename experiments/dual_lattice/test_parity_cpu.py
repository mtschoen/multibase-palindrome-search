"""Exact parity of bin/tripal_dual_cpu with MuditAtrey's hexdfs.

The method and the reference engine are MuditAtrey's
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT). Every comparison runs
the patched reference build (bin/reference/patched, see build_reference.sh) in
the certified configuration (TP_DUAL=1, --r5 0, 2 threads, default cut 12)
under WSL. That same run dumps the dual-lattice plans it used into a
test-specific directory under bin/dual_lattice/parity_plans, and our program
reads them with --plan-dir, so both sides search with identical windows.

Our program mirrors his node, prune and leaf increments. Like his engine it
counts a leaf only when the completed number passes the leaf check (a decimal
palindrome, or a weak one with --weak); a completed number that fails the check
counts as a prune.

One deliberate difference: our mod 11 leaf sieve uses the true decimal length,
while his dec_digits_of returns the length of 2^(B-1). Every parity check
therefore runs twice: with the sieve off on both sides (his TP_NOMOD11=1, our
--no-mod11) at every length, and with the sieve on only at bit lengths whose
range [2^(B-1), 2^B) holds no power of ten, where the two lengths agree.
"""

import os
import pathlib
import random
import subprocess
import sys
import unittest

from experiments.dual_lattice import measure_growth, orbits

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
PATCHED_BINARY = pathlib.Path(os.environ.get(
    'DUAL_LATTICE_PATCHED_BINARY',
    REPOSITORY_ROOT / 'bin' / 'reference' / 'patched' / 'engine' / 'tripal'))
EXECUTABLE_SUFFIX = '.exe' if sys.platform == 'win32' else ''
# A test-specific build, so the parity run never replaces the production bin/tripal_dual_cpu.
OUR_BINARY = REPOSITORY_ROOT / 'bin' / ('tripal_dual_cpu_parity' + EXECUTABLE_SUFFIX)
# The normal build of build_cuda.bat; the GPU tests skip when it is absent.
GPU_BINARY = REPOSITORY_ROOT / 'bin' / ('tripal_dual_cuda' + EXECUTABLE_SUFFIX)
OUR_SOURCES = ['src/tripal_dual_cpu.c', 'src/dual/search_cpu.c', 'src/dual/plan.c', 'src/dual/plan_load.c',
               'src/dual/audit.c']
PLAN_ROOT = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'parity_plans'
WSL_DISTRIBUTION = measure_growth.WSL_DISTRIBUTION
# A hang guard, never an assertion about execution speed.
TIMEOUT = float(os.environ.get('DUAL_PARITY_TIMEOUT_SECONDS', '600'))

# Bit lengths whose search meets an interval that straddles a power of ten (the
# carry out of the low digits runs through only nines, so lo and hi have
# different decimal lengths and the 2-adic test must not prune). His hexdfs
# table does not report this, so they were found once (2026-12-08) with
# `bin/tripal_dual_cpu 1 30 --plan-dir <plans dumped for hex 1-30> --diagnostics`,
# which prints `straddle B=<b> nodes=<n>`: B = 20, 24, 44, 67, 87 and 110 have
# one such node each (none at hex 64, 65 or 80).
STRADDLE_BIT_LENGTHS = (87, 110)

_reference_cache = {}


def wsl_path(path):
    return subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'wslpath', '-a', pathlib.Path(path).as_posix()],
                          stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def plan_directory(hex_from, hex_to):
    return PLAN_ROOT / ('%d-%d' % (hex_from, hex_to))


def sieve_parity_holds(bit_length):
    """True when no power of ten lies in [2^(B-1), 2^B): every B-bit number then has the digit count of 2^(B-1),
    the count his mod 11 sieve uses."""
    return len(str(2 ** (bit_length - 1))) == len(str(2 ** bit_length - 1))


def run_reference(hex_from, hex_to, extra_environment=(), threads=2, cut=None, directory=None):
    """His hexdfs in the certified configuration; also dumps the plans it used. Returns {B: signature}."""
    directory = directory or plan_directory(hex_from, hex_to)
    key = (hex_from, hex_to, tuple(extra_environment), threads, cut, str(directory))
    if key not in _reference_cache:
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob('*.plan'):      # every plan read afterwards comes from this run
            stale.unlink()
        environment = ['TP_DUAL=1', 'TP_PLANDUMP=' + wsl_path(directory) + '/%d.plan', *extra_environment]
        command = ['wsl', '-d', WSL_DISTRIBUTION, '--', 'env', *environment, wsl_path(PATCHED_BINARY), 'hexdfs',
                   '--hex-from', str(hex_from), '--hex-to', str(hex_to), '--r5', '0', '--threads', str(threads)]
        if cut is not None:
            command += ['--cut', str(cut)]
        process = subprocess.run(command, stdout=subprocess.PIPE, text=True, timeout=TIMEOUT)
        records = measure_growth.parse_hexdfs_output(process.stdout, process.returncode)
        if process.returncode != 0 or not records or not all(record.complete for record in records):
            raise AssertionError('reference run failed: ' + process.stdout[-2000:])
        _reference_cache[key] = {record.bit_length: (record.nodes, record.prunes, record.leaves,
                                                     tuple(sorted(record.hits)))
                                 for record in records}
    return _reference_cache[key]


def run_ours(hex_from, hex_to, *arguments, check=True, binary=OUR_BINARY):
    process = subprocess.run([str(binary), str(hex_from), str(hex_to), *map(str, arguments)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=TIMEOUT)
    if check and process.returncode != 0:
        raise AssertionError('%s failed (%d): %s' % (binary.name, process.returncode, process.stderr))
    return process


def parse_ours(output):
    """Returns ({B: signature}, {B: straddle nodes}); checks HIT lines against each length's hit list."""
    results, straddles, pending = {}, {}, []
    for line in output.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == 'HIT':
            pending.append(int(fields[1]))
        elif fields[0] == 'straddle':
            values = dict(field.split('=', 1) for field in fields[1:])
            straddles[int(values['B'])] = int(values['nodes'])
        elif fields[0] == 'length':
            values = dict(field.split('=', 1) for field in fields[1:])
            if values.get('complete') != '1':
                raise AssertionError('incomplete length: ' + line)
            hits = tuple(sorted(int(hit) for hit in values['hits'].split(',') if hit))
            if tuple(sorted(pending)) != hits:
                raise AssertionError('HIT lines disagree with hits= for ' + line)
            pending = []
            results[int(values['B'])] = (int(values['nodes']), int(values['prunes']), int(values['leaves']), hits)
    return results, straddles


def ours(hex_from, hex_to, *arguments, binary=OUR_BINARY):
    return parse_ours(run_ours(hex_from, hex_to, *arguments, binary=binary).stdout)[0]


def ours_with_plans(hex_from, hex_to, *arguments, binary=OUR_BINARY):
    return ours(hex_from, hex_to, '--plan-dir', plan_directory(hex_from, hex_to), *arguments, binary=binary)


def closed_form_count(bit_length):
    """Numbers of exactly B bits palindromic in bases 2 and 16 (issue 1 of this repository)."""
    half = (hex_length(bit_length) + 1) // 2
    return 2 ** (2 * half - 1 if bit_length % 4 in (0, 3) else half - 1)


def hex_length(bit_length):
    return (bit_length + 3) // 4


def plan_level_count(path):
    return sum(1 for line in path.read_text().splitlines() if line.startswith('level '))


def setUpModule():
    OUR_BINARY.parent.mkdir(exist_ok=True)
    flags = ['-O2', '-Wall', '-Wextra']
    compilation = subprocess.run(['clang', *flags, '-o', str(OUR_BINARY), *OUR_SOURCES], cwd=REPOSITORY_ROOT,
                                 capture_output=True, text=True, timeout=TIMEOUT)
    if compilation.returncode != 0 or compilation.stderr:
        raise AssertionError('building tripal_dual_cpu failed:\n' + compilation.stderr)


class StandaloneTests(unittest.TestCase):
    """Checks that need no reference engine."""

    def test_known_hits(self):
        results = ours(1, 1)
        self.assertEqual(sorted(results), [1, 2, 3, 4])
        self.assertEqual(sorted(hit for signature in results.values() for hit in signature[3]), [1, 3, 5, 7, 9])

    def test_unpruned_leaves_match_closed_form(self):
        # Every full assignment ends as a leaf (passes the leaf check) or a leaf-level prune (fails it); with
        # --no-prune nothing above the leaves is pruned, so the two together count every assignment.
        results = ours(1, 20, '--no-prune')
        self.assertEqual(sorted(results), list(range(1, 81)))
        total = 0
        for bit_length, (nodes, prunes, leaves, hits) in sorted(results.items()):
            with self.subTest(bit_length=bit_length):
                self.assertEqual(prunes + leaves, closed_form_count(bit_length))
                self.assertEqual(leaves, len(hits))
            total += prunes + leaves
        self.assertEqual(total, sum(closed_form_count(bit_length) for bit_length in range(1, 81)))

    def test_dual_eligible_length_needs_a_plan(self):
        empty = PLAN_ROOT / 'empty'
        empty.mkdir(parents=True, exist_ok=True)
        for arguments in ((), ('--plan-dir', empty)):
            with self.subTest(arguments=arguments):
                process = run_ours(64, 64, *arguments, check=False)
                self.assertNotEqual(process.returncode, 0)
                self.assertIn('plan', process.stderr)


    def test_length_lines_state_certification_and_frontier(self):
        self.check_certification(OUR_BINARY)

    @unittest.skipUnless(GPU_BINARY.exists(), 'GPU driver not built (build_cuda.bat)')
    def test_gpu_length_lines_state_certification_and_frontier(self):
        self.check_certification(GPU_BINARY)
        # every shard of a split names the frontier of the whole length (total before the shard filter)
        runs = [length_values(14, 14, '--no-prune', *(('--shard', shard) if shard else ()), binary=GPU_BINARY)
                for shard in (None, '0/3', '1/3', '2/3')]
        for bits in range(53, 57):
            frontiers = {(run[bits]['frontier_depth'], run[bits]['frontier_total']) for run in runs}
            self.assertEqual(len(frontiers), 1, (bits, frontiers))
            self.assertGreater(int(frontiers.pop()[1]), 0)

    def check_certification(self, binary):
        for arguments, certified in (((), '1'), (('--no-prune',), '0'), (('--no-mod11',), '0'),
                                     (('--weak', 3), '0'), (('--offset', 5), '0')):
            with self.subTest(binary=binary.name, arguments=arguments):
                lines = length_values(1, 8, *arguments, binary=binary)
                self.assertEqual(sorted(lines), list(range(1, 33)))
                for values in lines.values():
                    self.assertEqual(values['certified'], certified)
                    self.assertTrue(all(key in values for key in ('cut', 'frontier_depth', 'frontier_total')))


def length_values(hex_from, hex_to, *arguments, binary=OUR_BINARY):
    """{B: {field: text}} of the length lines of one run."""
    lines = [line.split() for line in run_ours(hex_from, hex_to, *arguments, binary=binary).stdout.splitlines()]
    return {int(values['B']): values for values in
            (dict(field.split('=', 1) for field in fields[1:]) for fields in lines if fields and fields[0] == 'length')}


@unittest.skipUnless(PATCHED_BINARY.exists(), 'patched reference build not present')
class ParityTests(unittest.TestCase):
    def assert_parity(self, hex_from, hex_to, bit_lengths=None, environment=(), arguments=(), threads=2, cut=None,
                      binary=OUR_BINARY):
        """Sieve off on both sides at every selected length; sieve on where sieve_parity_holds. Returns our
        sieve-on and sieve-off results. binary is the CPU test build or the GPU driver."""
        results = []
        for sieve_on in (False, True):
            reference = run_reference(hex_from, hex_to, [*environment, *([] if sieve_on else ['TP_NOMOD11=1'])],
                                      threads, cut)
            mine = ours_with_plans(hex_from, hex_to, *arguments, *([] if sieve_on else ['--no-mod11']), binary=binary)
            self.assertEqual(sorted(mine), sorted(reference))
            for bit_length in bit_lengths or sorted(reference):
                if sieve_on and not sieve_parity_holds(bit_length):
                    continue
                with self.subTest(bit_length=bit_length, sieve_on=sieve_on):
                    self.assertEqual(mine[bit_length], reference[bit_length])
            results.append(mine)
        return results[1], results[0]

    def test_counts_small_lengths(self):
        mine = self.assert_parity(1, 30)[0]
        self.assertEqual(sorted(mine), list(range(1, 121)))
        self.assertGreater(sum(map(sieve_parity_holds, range(1, 121))), 60)

    def test_counts_dual_active(self):
        self.check_counts_dual_active(OUR_BINARY)

    @unittest.skipUnless(GPU_BINARY.exists(), 'GPU driver not built (build_cuda.bat)')
    def test_gpu_counts_dual_active(self):
        self.check_counts_dual_active(GPU_BINARY)

    def check_counts_dual_active(self, binary):
        for length in (64, 65, 80):
            with self.subTest(hex_length=length, binary=binary.name):
                self.assert_parity(length, length, binary=binary)
                levels = [plan_level_count(plan_directory(length, length) / ('%d.plan' % bits))
                          for bits in (4 * length - 1, 4 * length)]
                self.assertTrue(all(count > 0 for count in levels), levels)
        # the sieve-on comparison covers lengths with dual levels too
        self.assertTrue(all(sieve_parity_holds(bits) for bits in (255, 259, 320)))

    def test_counts_low_families(self):
        for length in (63, 64):
            with self.subTest(hex_length=length):
                self.assert_parity(length, length, [4 * length - 3, 4 * length - 2])

    def test_counts_straddle(self):
        for bit_length in STRADDLE_BIT_LENGTHS:
            length = hex_length(bit_length)
            with self.subTest(bit_length=bit_length):
                self.assert_parity(length, length, [bit_length])
                process = run_ours(length, length, '--plan-dir', plan_directory(length, length), '--diagnostics')
                self.assertGreater(parse_ours(process.stdout)[1][bit_length], 0)

    def test_cut_matches_reference_threading(self):
        # His count depends on the task cut: a task restarts with no shared decimal prefix, which switches the
        # dual test off at the cut level. --cut 0 is his single-threaded path.
        for threads, cut, our_cut in ((2, 20, 20), (1, None, 0)):
            with self.subTest(threads=threads, cut=cut):
                self.assert_parity(64, 64, arguments=('--cut', our_cut), threads=threads, cut=cut)

    def test_weak_palindromes(self):
        for weak in range(3, 10):
            with self.subTest(weak=weak):
                pruned, pruned_no_sieve = self.assert_parity(20, 24, environment=['TP_WEAKPAL=%d' % weak],
                                                             arguments=('--weak', weak))
                unpruned = ours(20, 24, '--weak', weak, '--no-prune')
                unpruned_no_sieve = ours(20, 24, '--weak', weak, '--no-prune', '--no-mod11')
                for with_pruning, without in ((pruned, unpruned), (pruned_no_sieve, unpruned_no_sieve)):
                    self.assertEqual({bits: signature[3] for bits, signature in with_pruning.items()},
                                     {bits: signature[3] for bits, signature in without.items()})
                self.assertTrue(any(signature[3] for signature in pruned.values()))

    def test_plans_do_not_depend_on_configuration(self):
        # The plan directory is keyed by hex range only, so every configuration must dump identical plans. Hex 24
        # has a dual level at every bit length and stays small even with TP_WEAKPAL=3 (weak runs barely prune).
        root = PLAN_ROOT / 'configuration'
        configurations = {'default': ((), 2, None), 'weak': (['TP_WEAKPAL=3'], 2, None),
                          'offset': (['TP_OFFSET=123456789'], 2, None), 'no_mod11': (['TP_NOMOD11=1'], 2, None),
                          'serial': ((), 1, None), 'cut4': ((), 2, 4)}
        dumps = {}
        for name, (environment, threads, cut) in configurations.items():
            run_reference(24, 24, environment, threads, cut, directory=root / name)
            dumps[name] = {path.name: path.read_text() for path in sorted((root / name).glob('*.plan'))}
        self.assertEqual(sorted(dumps['default']), ['93.plan', '94.plan', '95.plan', '96.plan'])
        self.assertTrue(all('\nlevel ' in text for text in dumps['default'].values()))
        for name, files in dumps.items():
            with self.subTest(configuration=name):
                self.assertEqual(files, dumps['default'])

    def test_mod11_sieve_uses_true_digit_count(self):
        self.check_mod11_sieve_uses_true_digit_count(OUR_BINARY)

    @unittest.skipUnless(GPU_BINARY.exists(), 'GPU driver not built (build_cuda.bat)')
    def test_gpu_mod11_sieve_uses_true_digit_count(self):
        self.check_mod11_sieve_uses_true_digit_count(GPU_BINARY)

    def check_mod11_sieve_uses_true_digit_count(self, binary):
        # 1030953209871 = 0xF00999900F (B=40) has 13 digits, one more than 2^39, and is not divisible by 11. His
        # dec_digits_of reports 12 digits, so his sieve drops it under TP_WEAKPAL=1 unless TP_NOMOD11=1. The odd
        # true length means a sound sieve must keep it.
        planted = 1030953209871
        self.assertEqual((planted.bit_length(), len(str(planted)), planted % 11), (40, 13, 2))
        run_reference(10, 10)                       # dumps the hex 10 plans
        for arguments in (('--weak', 1), ('--weak', 1, '--no-prune')):
            with self.subTest(arguments=arguments):
                self.assertIn(planted, ours_with_plans(10, 10, *arguments, binary=binary)[40][3])

    def test_planted_offset(self):
        self.check_planted_offset(OUR_BINARY)

    @unittest.skipUnless(GPU_BINARY.exists(), 'GPU driver not built (build_cuda.bat)')
    def test_gpu_planted_offset(self):
        self.check_planted_offset(GPU_BINARY)

    def check_planted_offset(self, binary):
        bit_length = 159
        generator = random.Random(20261208)
        top_mask = sum(1 << site for site in top_orbit_sites(bit_length))
        free = orbits.free_orbits(bit_length)
        planted = top_mask + sum(orbit.mask for orbit in free if generator.random() < 0.5)
        self.assertEqual(format(planted, 'b'), format(planted, 'b')[::-1])
        self.assertEqual(format(planted, 'x'), format(planted, 'x')[::-1])
        # 9 + 23 digits + middle digit + the 23 reversed + 9: a 49-digit palindrome above any 160-bit N0.
        side = ''.join(generator.choice('0123456789') for _ in range(23))
        palindrome = int('9' + side + generator.choice('0123456789') + side[::-1] + '9')
        self.assertEqual(len(str(palindrome)), 49)
        self.assertEqual(str(palindrome), str(palindrome)[::-1])
        offset = palindrome - planted
        self.assertGreater(offset, 0)
        length = hex_length(bit_length)
        mine = self.assert_parity(length, length, environment=['TP_OFFSET=%d' % offset],
                                  arguments=('--offset', offset), binary=binary)[0]
        self.assertTrue(sieve_parity_holds(bit_length))
        self.assertIn(palindrome, mine[bit_length][3])


def top_orbit_sites(bit_length):
    """Sites tied to the top bit (forced to 1) under the hex and binary mirrors."""
    length = hex_length(bit_length)
    pending, seen = [bit_length - 1], set()
    while pending:
        site = pending.pop()
        if site in seen:
            continue
        seen.add(site)
        pending.append(4 * (length - 1 - site // 4) + site % 4)
        if site < bit_length:
            pending.append(bit_length - 1 - site)
    return sorted(seen)


if __name__ == '__main__':
    unittest.main()
