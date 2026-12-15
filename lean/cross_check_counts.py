"""Node counts of the Rule 1 + Rule 4 orbit tree, for comparison with `lake exe bench`.

Built from the repository's own orbit construction and prefix code (experiments/dual_lattice/proof_checks.py:
`structure`, `shared_prefix_code`, `is_decimal_palindrome`), with no Lean involved. A node is every child examined:
each assignment of a level's free orbits, including children then discarded by Rule 1 and leaves. The Lean checker
(TriPalChecker/Tree.lean) builds its tree from hex digits instead of orbit masks, so equal per-bit-length counts and
hits show that the two trees coincide.

Usage, from the repository root:
  python -B lean/cross_check_counts.py FIRST LAST
and compare its `bits B nodes N hits H` lines with `lake exe bench FIRST LAST` (run in lean/).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from experiments.dual_lattice import proof_checks as checks  # noqa: E402


def count(bits):
    free, depth_max, _, _, _, forced = checks.structure(bits)
    width_after = [sum(orbit.mask for orbit in free if orbit.level > depth) for depth in range(depth_max)]
    by_level = [[orbit for orbit in free if orbit.level == depth] for depth in range(depth_max)]
    nodes = 0
    hits = []

    def visit(low, depth):
        nonlocal nodes
        mine = by_level[depth]
        for choice in range(1 << len(mine)):
            child = low
            for index, orbit in enumerate(mine):
                if choice >> index & 1:
                    child |= orbit.mask
            nodes += 1
            if depth == depth_max - 1:
                if checks.is_decimal_palindrome(child):
                    hits.append(child)
                continue
            prefix = checks.shared_prefix_code(child, width_after[depth])
            if prefix > 0:
                text = str(child)
                reversed_prefix = sum(int(text[index]) * 10 ** index for index in range(prefix))
                if (reversed_prefix - child) % (1 << min(prefix, 4 * (depth + 1))):
                    continue
            visit(child, depth + 1)

    visit(forced, 0)
    return nodes, hits


def main(argv):
    first, last = int(argv[1]), int(argv[2])
    total = 0
    for bits in range(first, last + 1):
        nodes, hits = count(bits)
        total += nodes
        print('bits %d nodes %d hits [%s]' % (bits, nodes, ', '.join(str(hit) for hit in hits)))
    print('total nodes %d' % total)


if __name__ == '__main__':
    main(sys.argv)
