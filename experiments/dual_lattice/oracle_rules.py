"""Prune predicates of the independent prune oracle.

Implements the "Oracle specification" of docs/VERIFICATION.md (items 1 to 7)
with Python integers. Deliberately shares no code with the search (src/dual/,
the native drivers) or with experiments/dual_lattice/orbits.py and
verify_plan.py.

Rules (the `rule` argument of `justify_prune`):

- "two_adic": item 4, the 2-adic test on a child at depth d < depth_max - 1.
- "dual": item 5, some valid 5^K window of the plan level for d fires.
- "five_adic_exact": the claim behind item 5 without a window: the target
  residue t is not a subset sum mod 5^K of the masks deeper than d. Not a rule
  the search uses; the oracle's own tests and the optional confirmation of
  item 5 use it.
- "leaf": item 6, the leaf at depth depth_max - 1 is not a decimal palindrome.
"""

from experiments.dual_lattice.oracle_orbits import build_length

RULES = ("two_adic", "dual", "five_adic_exact", "leaf")
SEARCH_RULES = ("two_adic", "dual", "leaf")
DEFAULT_SUBSET_SUM_ORBIT_LIMIT = 40
BITSET_MODULUS_LIMIT = 5 ** 9
DEFAULT_BRUTE_FORCE_LIMIT = 1 << 20


class PlanLevel:
    """One plan level: depth `level`, modulus 5^K, undecided count, windows."""

    def __init__(self, level, modulus_exponent, undecided, windows):
        self.level = level
        self.modulus_exponent = modulus_exponent
        self.undecided = undecided
        self.windows = [tuple(window) for window in windows]


class Verdict:
    def __init__(self, justified, rule, reason, details=None):
        self.justified = justified
        self.rule = rule
        self.reason = reason
        self.details = details if details is not None else {}

    def __repr__(self):
        return "Verdict(justified=%r, rule=%r, reason=%r)" % (
            self.justified, self.rule, self.reason)


def leading_digit_prefix(value, width):
    """Item 3: P = prefix(x, w), the shared leading decimal digits of [x, x+w].

    y = x + w, lowered by one if it ends in 0; 0 when x and y differ in length.
    """
    upper = value + width
    if upper % 10 == 0:
        upper -= 1
    if upper < value:
        return 0
    lower_text, upper_text = str(value), str(upper)
    if len(lower_text) != len(upper_text):
        return 0
    shared = 0
    for lower_digit, upper_digit in zip(lower_text, upper_text):
        if lower_digit != upper_digit:
            break
        shared += 1
    return shared


def lemma_c_prefix(value, width):
    """The code's prefix p by the case analysis of Lemma C (width >= 1)."""
    digit_count = len(str(value))
    width_digits = len(str(width))
    if digit_count < width_digits:
        return 0
    power = 10 ** width_digits
    quotient, remainder = divmod(value, power)
    if remainder + width <= power:
        return digit_count - width_digits
    quotient_text = str(quotient) if quotient > 0 else ""
    for index in range(len(quotient_text) - 1, -1, -1):
        if quotient_text[index] != "9":
            return index
    return 0


def reversed_prefix(value, count):
    """R(x, p) = sum over i < p of a_i(x) * 10^i (a_0 the leading digit)."""
    text = str(value)[:count]
    return int(text[::-1]) if text else 0


def is_decimal_palindrome(value):
    text = str(value)
    return text == text[::-1]


def is_weak_palindrome(value, order):
    """True if the bottom `order` decimal digits mirror the top `order` digits."""
    text = str(value)
    if order <= 0 or len(text) < order:
        return False
    return text[-order:] == text[:order][::-1]


def window_status(lambda_value, negabs, span, masks, modulus):
    """Item 5 validity of one window, recomputed from the masks.

    The file's negabs must equal the recomputed neg reduced into [0, Q) (the
    plan format stores it reduced), and the file's span must be at least the
    recomputed pos + neg. Returns (valid, recomputed_negabs, recomputed_span).
    """
    negative_total = 0
    positive_total = 0
    for mask in masks:
        centred = (lambda_value * mask) % modulus
        if 2 * centred > modulus:
            centred -= modulus
        if centred < 0:
            negative_total -= centred
        else:
            positive_total += centred
    recomputed_negabs = negative_total % modulus
    recomputed_span = positive_total + negative_total
    valid = negabs == recomputed_negabs and span >= recomputed_span
    return valid, recomputed_negabs, recomputed_span


def residue_reachable(target, masks, modulus, orbit_limit=DEFAULT_SUBSET_SUM_ORBIT_LIMIT):
    """Is some subset sum of `masks` congruent to `target` mod `modulus`?

    Exact: a rotating bitset for small moduli, meet in the middle for at most
    `orbit_limit` masks. Returns None when neither applies.
    """
    target %= modulus
    if modulus <= BITSET_MODULUS_LIMIT:
        full = (1 << modulus) - 1
        reachable = 1
        for mask in masks:
            shift = mask % modulus
            if shift:
                reachable |= ((reachable << shift) | (reachable >> (modulus - shift))) & full
        return bool((reachable >> target) & 1)
    if len(masks) > orbit_limit:
        return None
    half = len(masks) // 2
    first_sums = _subset_sums(masks[:half], modulus)
    for second in _subset_sums(masks[half:], modulus):
        if (target - second) % modulus in first_sums:
            return True
    return False


def _subset_sums(masks, modulus):
    sums = {0}
    for mask in masks:
        sums |= {(total + mask) % modulus for total in sums}
    return sums


def subtree_values(base, masks):
    """Every integer of S(c): base plus each subset sum of `masks`."""
    values = [base]
    for mask in masks:
        values += [value + mask for value in values]
    return values


def brute_force_subtree(base, masks, weak_order, limit=DEFAULT_BRUTE_FORCE_LIMIT):
    """Item 7: enumerate S(c); report decimal palindromes and weak palindromes."""
    if len(masks) > limit.bit_length() - 1:
        return {"enumerated": 0, "skipped": "subtree has 2^%d integers" % len(masks)}
    palindromes = []
    weak = []
    count = 0
    for value in subtree_values(base, masks):
        count += 1
        if is_decimal_palindrome(value):
            palindromes.append(value)
        elif is_weak_palindrome(value, weak_order):
            weak.append(value)
    return {"enumerated": count, "palindromes": palindromes[:5],
            "weak_palindromes": weak[:5], "weak_order": weak_order,
            "violations": len(palindromes) + len(weak)}


def normalise_digits(low_digits):
    """Accept a list of ints or a hex string, least significant digit first."""
    if isinstance(low_digits, str):
        return [int(character, 16) for character in low_digits]
    return list(low_digits)


def justify_prune(bits, depth, low_digits, rule, plan_level=None, window_index=None,
                  modulus_exponent=None, reported_prefix=None, reported_value=None,
                  brute_force=False,
                  brute_force_limit=DEFAULT_BRUTE_FORCE_LIMIT,
                  subset_sum_orbit_limit=DEFAULT_SUBSET_SUM_ORBIT_LIMIT):
    """Decide whether the prune of the child (bits, depth, low_digits) by `rule` is justified.

    `low_digits` holds h_0..h_depth (depth + 1 digits). `plan_level` is a
    PlanLevel for rule "dual"; `modulus_exponent` is K for "five_adic_exact".
    `reported_value`, when given, is the child's value as the search held it;
    it must equal lo(depth + 1) built from the digits.
    """
    try:
        digits = normalise_digits(low_digits)
    except (TypeError, ValueError) as error:
        return Verdict(False, rule, "malformed: digits unreadable (%s)" % error)
    if rule not in RULES:
        return Verdict(False, rule, "malformed: unknown rule")
    try:
        structure = build_length(bits)
    except ValueError as error:
        return Verdict(False, rule, "malformed: %s" % error)
    if not isinstance(depth, int) or not 0 <= depth < structure.depth_max:
        return Verdict(False, rule, "malformed: depth %r outside 0..%d" % (
            depth, structure.depth_max - 1))
    if len(digits) != depth + 1:
        return Verdict(False, rule, "malformed: %d digits for depth %d" % (len(digits), depth))
    problem = structure.digit_problem(digits)
    if problem is not None:
        return Verdict(False, rule, "malformed: " + problem)
    if reported_value is not None and reported_value != structure.node_value(digits, depth + 1):
        return Verdict(False, rule, "malformed: reported value differs from lo(depth + 1)")
    arguments = (structure, depth, digits)
    if rule == "leaf":
        verdict = _justify_leaf(*arguments)
    elif rule == "two_adic":
        verdict = _justify_two_adic(*arguments, reported_prefix)
    elif rule == "dual":
        verdict = _justify_dual(*arguments, plan_level, window_index, reported_prefix,
                                subset_sum_orbit_limit)
    else:
        verdict = _justify_five_adic(*arguments, modulus_exponent, subset_sum_orbit_limit)
    if brute_force and rule != "leaf" and "subtree_base" in verdict.details:
        report = brute_force_subtree(
            verdict.details.pop("subtree_base"), structure.masks_deeper_than(depth),
            verdict.details.get("weak_order", 0), brute_force_limit)
        verdict.details["brute_force"] = report
        if report.get("violations"):
            verdict.justified = False
            verdict.reason = "brute force found %d (weak) palindromes in the pruned subtree" % (
                report["violations"])
    verdict.details.pop("subtree_base", None)
    return verdict


def _justify_leaf(structure, depth, digits):
    if depth != structure.depth_max - 1:
        return Verdict(False, "leaf", "leaf prune at non-leaf depth %d" % depth)
    value = structure.node_value(digits, structure.depth_max)
    if is_decimal_palindrome(value):
        return Verdict(False, "leaf", "leaf %d is a decimal palindrome" % value,
                       {"value": value})
    return Verdict(True, "leaf", "not a decimal palindrome", {"value": value})


def _justify_two_adic(structure, depth, digits, reported_prefix):
    if depth >= structure.depth_max - 1:
        return Verdict(False, "two_adic", "2-adic prune at leaf depth %d" % depth)
    value = structure.node_value(digits, depth + 1)
    width = structure.width_after(depth)
    prefix = leading_digit_prefix(value, width)
    code_prefix = lemma_c_prefix(value, width)
    details = {"prefix": prefix, "lemma_c_prefix": code_prefix, "subtree_base": value,
               "weak_order": prefix}
    _record_reported_prefix(details, reported_prefix, code_prefix, 1, prefix)
    if prefix == 0:
        return Verdict(False, "two_adic", "interval shares no decimal prefix", details)
    # The cap never binds: two integers sharing more than D - k leading digits
    # differ by less than 10^(k-1) <= W(d), so P <= D(x) - D(W(d)); with
    # W(d) >= 2^(4(L-2-d)) and x < 2^(4L) that gives P < 1.21 d + 3.41 < 4(d+1).
    # It is kept because Lemma B only fixes the low 4(d+1) bits.
    compared = min(prefix, 4 * (depth + 1))
    details["compared_bits"] = compared
    difference = (reversed_prefix(value, prefix) - value) % (1 << compared)
    if difference == 0:
        return Verdict(False, "two_adic", "reversed prefix agrees in the low %d bits" % compared,
                       details)
    return Verdict(True, "two_adic", "low %d bits disagree" % compared, details)


def _record_reported_prefix(details, reported_prefix, code_prefix, minimum, oracle_prefix):
    """A reported prefix must be Lemma C's p, at least `minimum` and at most P (Lemma F).

    The search prunes by Rule 1 only with p >= 1 and by Rule 2 only with a node
    prefix >= K (a prefix reset to 0 at the cut disables both), so a prune with
    a smaller reported prefix cannot come from the search as proved.
    """
    if reported_prefix is None:
        return
    details["reported_prefix"] = reported_prefix
    details["reported_prefix_consistent"] = (
        reported_prefix == code_prefix and minimum <= reported_prefix <= oracle_prefix)


def _node_target(structure, depth, digits, exponent, rule):
    """Shared setup of items 5 and its exact variant; returns (details, problem)."""
    if not 1 <= depth <= structure.depth_max - 2:
        return None, "%s prune at depth %d outside 1..%d" % (rule, depth, structure.depth_max - 2)
    if not isinstance(exponent, int) or exponent < 1:
        return None, "modulus exponent %r is not a positive integer" % (exponent,)
    node_value = structure.node_value(digits, depth)
    node_width = structure.width_after(depth - 1)
    prefix = leading_digit_prefix(node_value, node_width)
    child_value = structure.node_value(digits, depth + 1)
    modulus = 5 ** exponent
    target = (reversed_prefix(node_value, exponent) - child_value) % modulus
    details = {"prefix": prefix, "lemma_c_prefix": lemma_c_prefix(node_value, node_width),
               "modulus_exponent": exponent, "target": target,
               "subtree_base": child_value, "weak_order": exponent}
    if exponent > prefix:
        return details, "K = %d exceeds the node prefix %d" % (exponent, prefix)
    return details, None


def _justify_dual(structure, depth, digits, plan_level, window_index, reported_prefix,
                  orbit_limit):
    if plan_level is None:
        return Verdict(False, "dual", "dual prune without a plan level")
    if plan_level.level != depth:
        return Verdict(False, "dual", "plan level %r is not the child depth %d" % (
            plan_level.level, depth))
    details, problem = _node_target(structure, depth, digits, plan_level.modulus_exponent, "dual")
    if details is None:
        return Verdict(False, "dual", problem)
    _record_reported_prefix(details, reported_prefix, details["lemma_c_prefix"],
                            plan_level.modulus_exponent, details["prefix"])
    if problem is not None:
        return Verdict(False, "dual", problem, details)
    masks = structure.masks_deeper_than(depth)
    modulus = 5 ** plan_level.modulus_exponent
    details["undecided_consistent"] = plan_level.undecided == len(masks)
    firing, invalid, inexact = [], [], []
    for index, (lambda_value, negabs, span) in enumerate(plan_level.windows):
        valid, recomputed_negabs, recomputed_span = window_status(
            lambda_value, negabs, span, masks, modulus)
        if not valid:
            invalid.append(index)
            continue
        if span != recomputed_span:
            inexact.append(index)
        if (lambda_value * details["target"] + negabs) % modulus > span:
            firing.append(index)
    details.update({"firing_windows": firing, "invalid_windows": invalid,
                    "inexact_windows": inexact})
    if window_index is not None:
        details["named_window"] = window_index
        details["named_window_fires"] = window_index in firing
        details["named_window_first"] = bool(firing) and firing[0] == window_index
    reachable = residue_reachable(details["target"], masks, modulus, orbit_limit)
    details["target_reachable"] = reachable
    if firing and reachable:
        return Verdict(False, "dual", "LEMMA CONTRADICTION: a valid window fired but the "
                       "target is a subset sum", details)
    if not firing:
        return Verdict(False, "dual", "no valid window fires", details)
    return Verdict(True, "dual", "valid window %d fires" % firing[0], details)


def _justify_five_adic(structure, depth, digits, exponent, orbit_limit):
    details, problem = _node_target(structure, depth, digits, exponent, "five_adic_exact")
    if details is None or problem is not None:
        return Verdict(False, "five_adic_exact", problem, details)
    masks = structure.masks_deeper_than(depth)
    reachable = residue_reachable(details["target"], masks, 5 ** exponent, orbit_limit)
    details["target_reachable"] = reachable
    if reachable is None:
        return Verdict(False, "five_adic_exact", "too many orbits to decide reachability",
                       details)
    if reachable:
        return Verdict(False, "five_adic_exact", "target residue is a subset sum", details)
    return Verdict(True, "five_adic_exact", "target residue is not a subset sum", details)
