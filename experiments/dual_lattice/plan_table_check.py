"""Compare the C plan tables with independently derived values for every bit length (proof gap 2).

The tables are our re-derivation of MuditAtrey's tp_orbits_build, hexplan_prepare and setup_state
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT) in src/dual/plan.c and search_tables_build
(src/dual/search_cpu.c). tests/plan_table_dump.c prints them; this module builds that dump with clang, runs it for
B = 1..512 and compares, field by field:
  - status (a length with no consistent assignment), hex_length, depth_max, root_lo = F, root_hi = 2^B - 1;
  - the free orbits in order (lowest site first) with mask and level;
  - per level d: viable_count = 2^f_d, and per child, in ascending digit order, the hex digit, the set mask, the
    clear mask, first_set and add11;
  - per level d: width_digits = digits of W_d and threshold = 10^width_digits - W_d (both 0 when W_d = 0), where W_d
    is the union of the free orbits of level > d.

Independence: the expected values come from orbits.py (union-find over the two mirrors) and enumeration_tree.py
(graph search over the same mirrors, written without importing orbits.py, which the comparison also cross-checks).
Neither shares code with plan.c or search_cpu.c, and every later quantity (subset sums, digits, decimal widths and
thresholds, residues mod 11) is computed with Python integers from those masks. The forced-zero orbits for the
clear masks come from enumeration_tree's component search. Nothing here reads the C sources.

Usage, from the repository root (builds bin/dual_lattice/audit/plan_table_dump, then compares; a few seconds):
  python -B -m experiments.dual_lattice.plan_table_check [--first 1] [--last 512] [--binary PATH]
Exit 0 when every field matches.
"""

import argparse
import dataclasses
import itertools
import pathlib
import subprocess
import sys

from experiments.dual_lattice import enumeration_tree, orbits

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXECUTABLE_SUFFIX = '.exe' if sys.platform == 'win32' else ''
DUMP_BINARY = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'audit' / ('plan_table_dump' + EXECUTABLE_SUFFIX)
DUMP_OUTPUT = REPOSITORY_ROOT / 'bin' / 'dual_lattice' / 'audit' / 'plan_tables.txt'
DUMP_SOURCES = ['tests/plan_table_dump.c', 'src/dual/search_cpu.c', 'src/dual/plan.c', 'src/dual/plan_load.c',
                'src/dual/audit.c']


@dataclasses.dataclass
class Comparison:
    bit_lengths: int = 0
    fields: int = 0
    mismatches: list = dataclasses.field(default_factory=list)

    def check(self, where, name, actual, expected):
        self.fields += 1
        if actual != expected:
            self.mismatches.append('%s %s: C %s, expected %s' % (where, name, actual, expected))

    def check_rows(self, where, name, labels, actual, expected):
        """Row by row, one field per label; a different row count is one mismatch."""
        self.check(where, name + ' count', len(actual), len(expected))
        for index, (actual_row, expected_row) in enumerate(zip(actual, expected)):
            for label, actual_value, expected_value in zip(labels, actual_row, expected_row):
                self.check('%s %s %d' % (where, name, index), label, actual_value, expected_value)


def parse_dump(text):
    """{B: {'plan': fields, 'orbits': [fields], 'levels': {d: fields}, 'children': {d: [fields]}}}."""
    lengths = {}
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0] not in ('plan', 'orbit', 'level', 'child'):
            continue
        values = dict(part.split('=', 1) for part in parts[1:])
        entry = lengths.setdefault(int(values['B']), {'plan': None, 'orbits': [], 'levels': {}, 'children': {}})
        if parts[0] == 'plan':
            entry['plan'] = values
        elif parts[0] == 'orbit':
            entry['orbits'].append(values)
        elif parts[0] == 'level':
            entry['levels'][int(values['d'])] = values
        else:
            entry['children'].setdefault(int(values['d']), []).append(values)
    return lengths


def components(bit_length):
    """All orbits (sorted site tuples) from enumeration_tree's own component search."""
    length = orbits.hex_length(bit_length)

    def neighbours(site):
        return [4 * (length - 1 - site // 4) + site % 4] + ([bit_length - 1 - site] if site < bit_length else [])
    return enumeration_tree._components(4 * length, neighbours)


def expected_children(bit_length, level, free, forced_one, forced_zero_masks):
    """Expected (digit, set, clear, first_set) per viable child of the level, ascending by digit."""
    low_sites = range(4 * level, 4 * level + 4)
    touching = [orbit for orbit in free if any(site in low_sites for site in orbit.sites)]
    one = forced_one if any(forced_one >> site & 1 for site in low_sites) else 0
    zero = 0
    for mask in forced_zero_masks:
        if any(mask >> site & 1 for site in low_sites):
            zero |= mask
    children = []
    for choice in itertools.product((0, 1), repeat=len(touching)):
        on = [orbit for orbit, bit in zip(touching, choice) if bit]
        off = [orbit for orbit, bit in zip(touching, choice) if not bit]
        set_mask = one | sum(orbit.mask for orbit in on)
        clear_mask = zero | sum(orbit.mask for orbit in off)
        first_set = sum(orbit.mask for orbit in on if orbit.level == level)
        children.append(((set_mask >> (4 * level)) & 15, set_mask, clear_mask, first_set))
    return sorted(children)


def compare_length(bit_length, dumped, comparison):
    where = 'B=%d' % bit_length
    plan = (dumped or {}).get('plan')
    if plan is None:
        comparison.mismatches.append('%s: no plan line' % where)
        return
    try:
        free = orbits.free_orbits(bit_length)
        tree = enumeration_tree.build_tree(bit_length)
    except (orbits.OrbitError, enumeration_tree.TreeError):
        comparison.check(where, 'status', plan['status'], '1')
        return
    comparison.check(where, 'status', plan['status'], '0')
    if plan['status'] != '0':
        return
    length = orbits.hex_length(bit_length)
    depth_max = (length + 1) // 2
    for name, expected in (('hex_length', length), ('depth_max', depth_max), ('orbits', len(free)),
                           ('root_lo', tree.forced), ('root_hi', (1 << bit_length) - 1)):
        actual = int(plan[name], 16) if name.startswith('root') else int(plan[name])
        comparison.check(where, name, actual, expected)
    by_level = {level: sorted(orbit.mask for orbit in free if orbit.level == level) for level in range(depth_max)}
    comparison.check(where, 'orbits per level (orbits.py vs enumeration_tree)',
                     [by_level[level] for level in range(depth_max)], [list(masks) for masks in tree.level_orbits])
    dumped_orbits = [(int(entry['level']), int(entry['mask'], 16)) for entry in dumped['orbits']]
    comparison.check_rows(where, 'orbit', ('level', 'mask'), dumped_orbits,
                          [(orbit.level, orbit.mask) for orbit in free])
    known = {site for orbit in free for site in orbit.sites} | {site for site in range(4 * length)
                                                                if tree.forced >> site & 1}
    forced_zero = [sum(1 << site for site in component) for component in components(bit_length)
                   if not known & set(component)]
    for level in range(depth_max):
        at = '%s d=%d' % (where, level)
        values = dumped['levels'].get(level)
        if values is None:
            comparison.mismatches.append('%s: no level line' % at)
            continue
        width = sum(orbit.mask for orbit in free if orbit.level > level)
        digits = len(str(width)) if width else 0
        comparison.check(at, 'viable', int(values['viable']), 1 << len(by_level[level]))
        comparison.check(at, 'width_digits', int(values['width_digits']), digits)
        comparison.check(at, 'threshold', int(values['threshold']), 10 ** digits - width if width else 0)
        expected = expected_children(bit_length, level, free, tree.forced, forced_zero)
        actual = [(int(entry['digit']), int(entry['set'], 16), int(entry['clear'], 16), int(entry['first_set']),
                   int(entry['add11'])) for entry in dumped['children'].get(level, [])]
        comparison.check_rows(at, 'child', ('digit', 'set', 'clear', 'first_set', 'add11'), actual,
                              [(*row, row[3] % 11) for row in expected])


def compare_dump(text, first, last):
    lengths = parse_dump(text)
    comparison = Comparison()
    for bit_length in range(first, last + 1):
        comparison.bit_lengths += 1
        compare_length(bit_length, lengths.get(bit_length), comparison)
    stray = sorted(set(lengths) - set(range(first, last + 1)))
    if stray:
        comparison.mismatches.append('dump has bit lengths outside the range: %s' % stray[:5])
    return comparison


def build_dump(binary=DUMP_BINARY):
    binary.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['clang', '-O2', '-Wall', '-Wextra', '-o', str(binary), *DUMP_SOURCES], cwd=REPOSITORY_ROOT,
                   check=True)


def run_dump(binary, first, last, output=DUMP_OUTPUT):
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, 'w', encoding='utf-8') as handle:
        subprocess.run([str(binary), str(first), str(last)], stdout=handle, check=True)
    return output.read_text(encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--first', type=int, default=1)
    parser.add_argument('--last', type=int, default=512)
    parser.add_argument('--binary', help='an existing dump binary (default: build %s)' % DUMP_BINARY.name)
    arguments = parser.parse_args(argv)
    binary = pathlib.Path(arguments.binary) if arguments.binary else DUMP_BINARY
    if not arguments.binary:
        build_dump(binary)
    comparison = compare_dump(run_dump(binary, arguments.first, arguments.last), arguments.first, arguments.last)
    for mismatch in comparison.mismatches[:20]:
        print('MISMATCH %s' % mismatch)
    print('plan tables: bit lengths %d..%d (%d), fields compared %d, mismatches %d'
          % (arguments.first, arguments.last, comparison.bit_lengths, comparison.fields, len(comparison.mismatches)))
    return 0 if not comparison.mismatches else 1


if __name__ == '__main__':
    sys.exit(main())
