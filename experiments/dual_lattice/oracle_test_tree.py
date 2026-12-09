"""A pure-Python search tree for testing the prune oracle.

Test support only. It walks the tree of docs/VERIFICATION.md ("The tree")
over the orbits of oracle_orbits.py and prunes with its own implementations
of Lemma C, Rule 1, the window test of Rule 2 on test-made windows, and the
exact 5-adic reachability rule. Shares no code with the native search.
"""

from experiments.dual_lattice.oracle_orbits import build_length
from experiments.dual_lattice.oracle_rules import PlanLevel

TEST_WINDOW_EXPONENT = 3
EXACT_EXPONENT_CAP = 4
WINDOWS_PER_LEVEL = 4


def code_prefix(value, width):
    """Lemma C written in the code's terms: threshold 10^k - W, then the nines walk."""
    digit_count = len(str(value))
    width_digits = len(str(width))
    if digit_count < width_digits:
        return 0
    power = 10 ** width_digits
    remainder = value % power
    if remainder <= power - width:
        return digit_count - width_digits
    leading = str(value)[:digit_count - width_digits]
    position = len(leading)
    while position > 0 and leading[position - 1] == "9":
        position -= 1
    return 0 if position == 0 else position - 1


def centred(value, modulus):
    value %= modulus
    return value - modulus if 2 * value > modulus else value


def make_window(lambda_value, masks, modulus):
    residues = [centred(lambda_value * mask, modulus) for mask in masks]
    negative = -sum(residue for residue in residues if residue < 0)
    positive = sum(residue for residue in residues if residue > 0)
    return (lambda_value, negative % modulus, positive + negative)


def make_test_plan(bits, exponent=TEST_WINDOW_EXPONENT):
    """Test windows: for each level 1..depth_max-2 the tightest lambdas with span < 5^K."""
    structure = build_length(bits)
    modulus = 5 ** exponent
    levels = {}
    for level in range(1, structure.depth_max - 1):
        masks = structure.masks_deeper_than(level)
        windows = sorted((make_window(lambda_value, masks, modulus)
                          for lambda_value in range(1, modulus)),
                         key=lambda window: (window[2], window[0]))
        windows = [window for window in windows if window[2] < modulus][:WINDOWS_PER_LEVEL]
        if windows:
            levels[level] = PlanLevel(level, exponent, len(masks), windows)
    return levels


def reachable_residues(masks, modulus):
    residues = {0}
    for mask in masks:
        residues |= {(residue + mask) % modulus for residue in residues}
    return residues


def reverse_top(value, count):
    return int(str(value)[:count][::-1])


class TreeWalk:
    """Depth-first walk of one bit length; collects prunes, leaves and hits."""

    def __init__(self, bits, plan_levels=None, exact_rule=True):
        self.exact_rule = exact_rule
        self.structure = build_length(bits)
        self.bits = bits
        self.plan_levels = plan_levels if plan_levels is not None else {}
        self.prunes = []
        self.descended = []
        self.hits = []
        self.covered = 0
        self._reachable_cache = {}

    def run(self):
        self._expand(0, self.structure.forced_one_mask, 0)
        return self

    def digits_of(self, value, depth):
        return [(value >> (4 * digit)) & 15 for digit in range(depth + 1)]

    def _expand(self, depth, node_value, node_prefix):
        orbits = self.structure.free_orbits_at_level(depth)
        for choice in range(1 << len(orbits)):
            set_mask = sum(orbit.mask for index, orbit in enumerate(orbits)
                           if (choice >> index) & 1)
            self._child(depth, node_value, node_prefix, node_value + set_mask)

    def _record(self, depth, child_value, rule, **extra):
        deeper = len(self.structure.masks_deeper_than(depth))
        self.covered += 1 << deeper
        entry = {"bits": self.bits, "depth": depth, "rule": rule,
                 "digits": self.digits_of(child_value, depth), "deeper_orbits": deeper}
        entry.update(extra)
        self.prunes.append(entry)

    def _child(self, depth, node_value, node_prefix, child_value):
        structure = self.structure
        if depth == structure.depth_max - 1:
            text = str(child_value)
            if text == text[::-1]:
                self.hits.append(child_value)
                self.covered += 1
            else:
                self._record(depth, child_value, "leaf")
            return
        if depth >= 1 and self._dual_fires(depth, node_value, node_prefix, child_value):
            return
        if self.exact_rule and depth >= 1 and node_prefix >= 1:
            exponent = min(node_prefix, EXACT_EXPONENT_CAP)
            modulus = 5 ** exponent
            target = (reverse_top(node_value, exponent) - child_value) % modulus
            if target not in self._reachable(depth, modulus):
                self._record(depth, child_value, "five_adic_exact", modulus_exponent=exponent)
                return
        width = structure.width_after(depth)
        prefix = code_prefix(child_value, width)
        if prefix > 0:
            compared = min(prefix, 4 * (depth + 1))
            if (reverse_top(child_value, prefix) - child_value) % (1 << compared):
                self._record(depth, child_value, "two_adic", prefix=prefix)
                return
        self.descended.append((depth, child_value, prefix))
        self._expand(depth + 1, child_value, prefix)

    def _dual_fires(self, depth, node_value, node_prefix, child_value):
        plan_level = self.plan_levels.get(depth)
        if plan_level is None or node_prefix < plan_level.modulus_exponent:
            return False
        modulus = 5 ** plan_level.modulus_exponent
        target = (reverse_top(node_value, plan_level.modulus_exponent) - child_value) % modulus
        for index, (lambda_value, negabs, span) in enumerate(plan_level.windows):
            if (lambda_value * target + negabs) % modulus > span:
                self._record(depth, child_value, "dual", window=index, prefix=node_prefix,
                             modulus_exponent=plan_level.modulus_exponent)
                return True
        return False

    def _reachable(self, depth, modulus):
        key = (depth, modulus)
        if key not in self._reachable_cache:
            self._reachable_cache[key] = reachable_residues(
                self.structure.masks_deeper_than(depth), modulus)
        return self._reachable_cache[key]


def sibling_value(structure, digits, depth, _):
    """lo(depth + 1) rebuilt in the test: digits j and L-1-j hold h_j, OR the forced orbit."""
    value = structure.forced_one_mask
    for digit in range(depth + 1):
        value |= digits[digit] << (4 * digit)
        value |= digits[digit] << (4 * (structure.hex_length - 1 - digit))
    return value


def independent_prefix(value, width):
    """Item 3 written again: shared leading digits of value and value + width (0 ends dropped)."""
    upper = value + width - (1 if (value + width) % 10 == 0 else 0)
    lower_text, upper_text = str(value), str(upper)
    if len(lower_text) != len(upper_text):
        return 0
    shared = 0
    while shared < len(lower_text) and lower_text[shared] == upper_text[shared]:
        shared += 1
    return shared
