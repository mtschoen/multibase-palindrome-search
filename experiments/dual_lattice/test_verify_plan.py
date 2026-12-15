"""Tests for the plan verifier, the orbit construction and the plan-dump patch.

Tests that need a plan or the engine run the patched reference build under WSL
(bin/reference/patched, built by build_reference.sh) and are skipped when it is
absent. Each run is hex 64 or 65, well under a second.
"""

import os
import pathlib
import subprocess
import tempfile
import unittest

from experiments.dual_lattice import measure_growth, orbits, verify_plan

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
PATCHED_BINARY = pathlib.Path(os.environ.get(
    'DUAL_LATTICE_PATCHED_BINARY',
    REPOSITORY_ROOT / 'bin' / 'reference' / 'patched' / 'engine' / 'tripal'))
UNPATCHED_BINARY = REPOSITORY_ROOT / 'bin' / 'reference' / 'palindromes-2-10-16' / 'engine' / 'tripal'
PLAN_DIRECTORY = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'plans'
WSL_DISTRIBUTION = measure_growth.WSL_DISTRIBUTION


def wsl_path(path):
    return subprocess.run(['wsl', '-d', WSL_DISTRIBUTION, '--', 'wslpath', '-a', pathlib.Path(path).as_posix()],
                          stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def run_engine(binary, hex_length, extra_environment=()):
    """Run hexdfs at one hex length in the certified configuration; return stdout."""
    command = ['wsl', '-d', WSL_DISTRIBUTION, '--', 'env', 'TP_DUAL=1', *extra_environment,
               wsl_path(binary), 'hexdfs', '--hex-from', str(hex_length), '--hex-to', str(hex_length),
               '--r5', '0', '--threads', '2']
    return subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True).stdout


def dump_plans(hex_length):
    PLAN_DIRECTORY.mkdir(parents=True, exist_ok=True)
    template = wsl_path(PLAN_DIRECTORY) + '/%d.plan'
    run_engine(PATCHED_BINARY, hex_length, ['TP_PLANDUMP=' + template])


def count_signature(output):
    return [(record.hex_length, record.bit_length, record.nodes, record.prunes, record.leaves, tuple(record.hits))
            for record in measure_growth.parse_hexdfs_output(output)]


class OrbitTests(unittest.TestCase):
    def test_free_orbit_count_matches_closed_form_for_every_length(self):
        for bit_length in range(1, 513):
            with self.subTest(bit_length=bit_length):
                self.assertEqual(len(orbits.free_orbits(bit_length)),
                                 orbits.expected_free_orbit_count(bit_length))

    def test_masks_are_disjoint_and_avoid_forced_sites(self):
        for bit_length in (64, 65, 255, 260):
            seen = 0
            for orbit in orbits.free_orbits(bit_length):
                self.assertEqual(seen & orbit.mask, 0)
                seen |= orbit.mask
            self.assertEqual(seen >> bit_length, 0)
            self.assertEqual(seen >> (bit_length - 1) & 1, 0)


class SyntheticPlanTests(unittest.TestCase):
    """Verifier soundness without the engine: a plan built in-test for bits 260, one level."""

    BIT_LENGTH = 260
    EXPONENT = 6

    @classmethod
    def setUpClass(cls):
        free = orbits.free_orbits(cls.BIT_LENGTH)
        cls.depth = next(depth for depth in range(1, 33) if orbits.undecided_count(free, depth) == 8)
        cls.masks = [orbit.mask for orbit in free if orbit.level > cls.depth]
        cls.modulus = 5 ** cls.EXPONENT
        candidates = [(window_span, multiplier) for multiplier in range(1, cls.modulus)
                      for window_span in [verify_plan.window_values(multiplier, cls.masks, cls.modulus)[2]]
                      if 0 < window_span < cls.modulus]
        cls.multiplier = min(candidates)[1]
        cls.wide_multiplier = next(multiplier for multiplier in range(1, cls.modulus)
                                   if verify_plan.window_values(multiplier, cls.masks, cls.modulus)[2] >= cls.modulus)

    def plan_text(self, multiplier=None, undecided=None, span_shift=0, negabs_shift=0, end=True):
        multiplier = self.multiplier if multiplier is None else multiplier
        negabs, span = verify_plan.window_values(multiplier, self.masks, self.modulus)[1:]
        lines = ['bits %d' % self.BIT_LENGTH, 'hex_length 65', 'depth_max 33', 'reference_sha synthetic',
                 'flint_version synthetic', 'level %d' % self.depth, 'modulus_exponent %d' % self.EXPONENT,
                 'undecided %d' % (len(self.masks) if undecided is None else undecided),
                 'window %d %d %d' % (multiplier, negabs + negabs_shift, span + span_shift)]
        return '\n'.join(lines + (['end'] if end else [])) + '\n'

    def verify_text(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / 'synthetic.plan'
            path.write_text(text)
            return verify_plan.verify_plan(str(path))

    def test_window_holds_for_every_subset_sum(self):
        negative_sum, negabs, span = verify_plan.window_values(self.multiplier, self.masks, self.modulus)
        self.assertEqual(negabs, (-negative_sum) % self.modulus)
        self.assertLess(span, self.modulus)
        for subset in range(1 << len(self.masks)):
            subset_sum = sum(mask for index, mask in enumerate(self.masks) if subset >> index & 1)
            self.assertLessEqual((self.multiplier * subset_sum - negative_sum) % self.modulus, span)

    def test_valid_synthetic_plan_passes(self):
        report = self.verify_text(self.plan_text())
        self.assertEqual((report.levels_checked, report.windows_checked), (1, 1))

    def test_tampered_span_fails(self):
        with self.assertRaisesRegex(verify_plan.PlanError, 'window 0.*span'):
            self.verify_text(self.plan_text(span_shift=-1))

    def test_tampered_negabs_fails(self):
        with self.assertRaisesRegex(verify_plan.PlanError, 'window 0.*negabs'):
            self.verify_text(self.plan_text(negabs_shift=1))

    def test_wide_window_rejected(self):
        with self.assertRaisesRegex(verify_plan.PlanError, 'wide'):
            self.verify_text(self.plan_text(multiplier=self.wide_multiplier))

    def test_wrong_undecided_count_fails(self):
        with self.assertRaisesRegex(verify_plan.PlanError, 'undecided'):
            self.verify_text(self.plan_text(undecided=len(self.masks) + 1))

    def test_missing_end_fails(self):
        with self.assertRaises(verify_plan.PlanError):
            self.verify_text(self.plan_text(end=False))


@unittest.skipUnless(PATCHED_BINARY.exists(), 'patched reference build not present')
class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dump_plans(65)
        cls.plan_path = PLAN_DIRECTORY / '260.plan'
        cls.plan_text = cls.plan_path.read_text()

    def verify_text(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / 'tampered.plan'
            path.write_text(text)
            return verify_plan.verify_plan(str(path))

    def test_valid_plan_passes(self):
        report = verify_plan.verify_plan(str(self.plan_path))
        self.assertGreater(report.levels_checked, 0)
        self.assertGreater(report.windows_checked, 0)

    def test_every_dumped_length_passes(self):
        for bit_length in range(257, 261):
            report = verify_plan.verify_plan(str(PLAN_DIRECTORY / (str(bit_length) + '.plan')))
            self.assertGreater(report.windows_checked, 0)

    def test_tampered_span_fails(self):
        lines = self.plan_text.splitlines()
        index = next(position for position, line in enumerate(lines) if line.startswith('window '))
        key, multiplier, negabs, span = lines[index].split()
        lines[index] = ' '.join((key, multiplier, negabs, str(int(span) - 1)))
        with self.assertRaises(verify_plan.PlanError) as context:
            self.verify_text('\n'.join(lines) + '\n')
        self.assertIn('window 0', str(context.exception))

    def test_wide_window_rejected(self):
        lines = self.plan_text.splitlines()
        index = next(position for position, line in enumerate(lines) if line.startswith('window '))
        level_lines = [line for line in lines[:index] if line.startswith('level ')]
        depth = int(level_lines[-1].split()[1])
        exponent = int([line for line in lines[:index] if line.startswith('modulus_exponent ')][-1].split()[1])
        modulus = 5 ** exponent
        masks = [orbit.mask for orbit in orbits.free_orbits(260) if orbit.level > depth]
        multiplier = next(candidate for candidate in range(2, 10 ** 6)
                          if verify_plan.window_values(candidate, masks, modulus)[2] >= modulus)
        negabs, span = verify_plan.window_values(multiplier, masks, modulus)[1:]
        lines[index] = 'window %d %d %d' % (multiplier, negabs, span)
        with self.assertRaises(verify_plan.PlanError) as context:
            self.verify_text('\n'.join(lines) + '\n')
        self.assertIn('wide', str(context.exception))

    def test_wrong_undecided_count_fails(self):
        lines = self.plan_text.splitlines()
        index = next(position for position, line in enumerate(lines) if line.startswith('undecided '))
        lines[index] = 'undecided %d' % (int(lines[index].split()[1]) + 1)
        with self.assertRaises(verify_plan.PlanError):
            self.verify_text('\n'.join(lines) + '\n')

    def test_missing_end_fails(self):
        with self.assertRaises(verify_plan.PlanError):
            self.verify_text(self.plan_text.replace('end\n', ''))


@unittest.skipUnless(PATCHED_BINARY.exists() and UNPATCHED_BINARY.exists(), 'reference builds not present')
class CountNeutralTests(unittest.TestCase):
    def test_patch_is_count_neutral(self):
        for hex_length in (64, 65):
            with self.subTest(hex_length=hex_length):
                unpatched = count_signature(run_engine(UNPATCHED_BINARY, hex_length))
                patched = count_signature(run_engine(PATCHED_BINARY, hex_length))
                self.assertTrue(unpatched)
                self.assertEqual(unpatched, patched)
                with tempfile.TemporaryDirectory() as directory:
                    template = wsl_path(directory) + '/%d.plan'
                    dumping = count_signature(run_engine(PATCHED_BINARY, hex_length, ['TP_PLANDUMP=' + template]))
                self.assertEqual(unpatched, dumping)


if __name__ == '__main__':
    unittest.main()
