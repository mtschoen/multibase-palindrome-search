"""Small integer-only checks of the dual-lattice soundness proof (docs/VERIFICATION.md, "Small integer checks").

The proof is about MuditAtrey's certified search for numbers palindromic in bases 2, 10 and 16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs` and `prune_check` in engine/src/search.c) as
ported to src/dual. `shared_prefix_code` transliterates `search_shared_prefix` (src/dual/search_step.h, his
`prune_check` prefix step); everything else is built from the definitions and `orbits.py`, with no native code.

Checks:
  structure  for every B in 1..S: free orbits lie on one level, the forced-one orbit lies on level 0, per-level
             orbit counts, 2^(f_d) viable digits per level, W_d >= 1 below the leaf level (Lemma A)
  prefix     the code's decimal prefix is a common prefix of the subtree interval on random intervals (Lemma C);
             every boundary-equality case has hi divisible by 10
  mod 11     every even-length decimal palindrome up to 8 digits is divisible by 11
  window     every subset sum lies inside a random window certificate (exhaustive subset sums)
  dfs        for every B in 5..E, a DFS with Rule 1 as the code computes it and the exact 5-adic residue rule
             (K = min(p, 3)); every pruned subtree is enumerated and must hold no decimal palindrome, and the hits
             must equal brute force

Usage, from the repository root (about 10 s on one core):
  python -B -m experiments.dual_lattice.proof_checks [S] [E]       (defaults 512 and 84)
Exit 0 when every check passes.
"""

import random
import sys

from experiments.dual_lattice import orbits

PREFIX_TRIALS = 200000
WINDOW_TRIALS = 3000
MOD11_DIGITS = 8
FIRST_DFS_BITS = 5


def mirror_sites(site, bits, length):
    """The sites a site is tied to: the hex mirror and, inside the number, the binary mirror."""
    return [4 * (length - 1 - site // 4) + site % 4] + ([bits - 1 - site] if site < bits else [])


def structure(bits):
    """Free orbits, depth_max, single-level flag, per-level counts, forced-one levels and mask."""
    length = orbits.hex_length(bits)
    depth_max = (length + 1) // 2
    free = orbits.free_orbits(bits)
    single_level = all(len({orbits.site_level(site, length) for site in orbit.sites}) == 1 for orbit in free)
    per_level = [sum(1 for orbit in free if orbit.level == depth) for depth in range(depth_max)]
    sites = {bits - 1}   # the forced-one orbit: closure of the top site under both mirrors
    pending = [bits - 1]
    while pending:
        for other in mirror_sites(pending.pop(), bits, length):
            if other not in sites:
                sites.add(other)
                pending.append(other)
    forced_one_levels = {orbits.site_level(site, length) for site in sites}
    return free, depth_max, single_level, per_level, forced_one_levels, sum(1 << site for site in sites)


def viable_digits(level, free, forced_one_mask):
    """The hex digits at position `level` over every choice of that level's orbits."""
    mine = [orbit for orbit in free if orbit.level == level]
    digits = set()
    for choice in range(1 << len(mine)):
        value = forced_one_mask
        for index, orbit in enumerate(mine):
            if choice >> index & 1:
                value |= orbit.mask
        digits.add((value >> (4 * level)) & 15)
    return digits, len(mine)


def check_structure(max_bits):
    bad = []
    for bits in range(1, max_bits + 1):
        free, depth_max, single, per_level, forced_levels, forced_mask = structure(bits)
        padding = 4 * orbits.hex_length(bits) - bits
        expected = [(2 if padding in (0, 1) else 1)] * depth_max
        expected[0] -= 1
        if not single or forced_levels != {0} or per_level != expected:
            bad.append((bits, single, forced_levels, per_level))
        if len(free) != orbits.expected_free_orbit_count(bits):
            bad.append((bits, 'count'))
        for level in range(depth_max):
            digits, count = viable_digits(level, free, forced_mask)
            if len(digits) != 1 << count:
                bad.append((bits, level, 'viable'))
        for depth in range(depth_max - 1):   # W_d > 0 for every non-leaf child depth
            if not any(orbit.level > depth for orbit in free):
                bad.append((bits, depth, 'empty width'))
    print('structure: bits 1..%d, failures %d %s' % (max_bits, len(bad), bad[:5]))
    return not bad


def shared_prefix_code(low, width):
    """Transliteration of search_shared_prefix (src/dual/search_step.h) without weak mode."""
    text = str(low)
    digit_count = len(text)
    width_digits = len(str(width)) if width else 0
    if width_digits <= 0 or digit_count < width_digits:
        return digit_count if width_digits <= 0 else 0
    threshold = 10 ** width_digits - width
    if low % 10 ** width_digits > threshold:
        index = digit_count - width_digits - 1
        while index >= 0 and text[index] == '9':
            index -= 1
        return 0 if index < 0 else index
    return digit_count - width_digits


def true_shared_prefix(values):
    texts = [str(value) for value in values]
    if len({len(text) for text in texts}) != 1:
        return 0
    prefix = 0
    while prefix < len(texts[0]) and len({text[prefix] for text in texts}) == 1:
        prefix += 1
    return prefix


def check_prefix_random(trials):
    """The code's prefix is a common prefix of [low, low + width - 1] and of low + width, unless low + width is
    divisible by 10 (the boundary-equality case)."""
    generator = random.Random(1)
    bad = equality = 0
    for _ in range(trials):
        low = generator.randrange(1, 10 ** generator.randrange(2, 30))
        width = generator.randrange(1, max(2, low))
        prefix = shared_prefix_code(low, width)
        last = low + width - 1
        endpoints_agree = str(low)[:prefix] == str(last)[:prefix] and len(str(low)) == len(str(last))
        width_digits = len(str(width))
        if low % 10 ** width_digits == 10 ** width_digits - width:
            equality += 1
            if (low + width) % 10:
                bad += 1
        elif prefix > 0 and not (endpoints_agree and str(low)[:prefix] == str(low + width)[:prefix]
                                 and len(str(low)) == len(str(low + width))):
            bad += 1
        if prefix > true_shared_prefix([low, last]):
            bad += 1
    print('prefix lemma, random intervals: trials %d, failures %d, equality cases %d (all hi divisible by 10)'
          % (trials, bad, equality))
    return bad == 0


def is_decimal_palindrome(number):
    text = str(number)
    return text == text[::-1]


def check_length_exhaustive(bits, totals):
    """DFS of one bit length; adds to totals and returns the number of failures."""
    free, depth_max, _, _, _, forced_mask = structure(bits)
    width_after = [sum(orbit.mask for orbit in free if orbit.level > depth) for depth in range(depth_max)]
    by_level = [[orbit for orbit in free if orbit.level == depth] for depth in range(depth_max)]
    hits = set()
    failures = 0

    def subtree(low, depth):
        values = [low]
        for level in range(depth + 1, depth_max):
            for orbit in by_level[level]:
                values = values + [value | orbit.mask for value in values]
        return values

    def visit(low, depth, node_prefix=0, node_reversed=0):
        nonlocal failures
        dual_modulus = None
        if 0 < depth < depth_max - 1 and node_prefix >= 1:
            # the strongest residue rule: the exact reachable set mod 5^K (every valid window under-approximates it)
            dual_modulus = 5 ** min(node_prefix, 3)
            reachable = {0}
            for orbit in free:
                if orbit.level > depth:
                    reachable |= {(residue + orbit.mask) % dual_modulus for residue in reachable}
        mine = by_level[depth]
        for choice in range(1 << len(mine)):
            child = low
            for index, orbit in enumerate(mine):
                if choice >> index & 1:
                    child |= orbit.mask
            if dual_modulus and (node_reversed - child) % dual_modulus not in reachable:
                totals['dual_pruned'] += 1
                failures += any(is_decimal_palindrome(value) for value in subtree(child, depth))
                continue
            if depth < depth_max - 1 and width_after[depth]:
                width_digits = len(str(width_after[depth]))
                if child % 10 ** width_digits == 10 ** width_digits - width_after[depth]:
                    totals['equality_nodes'] += 1
            if depth == depth_max - 1:
                if is_decimal_palindrome(child):
                    hits.add(child)
                continue
            prefix = shared_prefix_code(child, width_after[depth])
            reversed_prefix = 0
            if prefix > 0:
                text = str(child)
                reversed_prefix = sum(int(text[index]) * 10 ** index for index in range(prefix))
                if (reversed_prefix - child) % (1 << min(prefix, 4 * (depth + 1))):
                    totals['two_adic_pruned'] += 1
                    failures += any(is_decimal_palindrome(value) for value in subtree(child, depth))
                    continue
            visit(child, depth + 1, prefix, reversed_prefix)

    visit(forced_mask, 0)
    values = [forced_mask]
    for orbit in free:
        values = values + [value | orbit.mask for value in values]
    brute = {value for value in values if is_decimal_palindrome(value)}
    if brute != hits:
        print('  B=%d hits %s brute %s' % (bits, sorted(hits), sorted(brute)))
        failures += 1
    return failures


def check_exhaustive(max_bits, first_bits=FIRST_DFS_BITS):
    totals = {'two_adic_pruned': 0, 'dual_pruned': 0, 'equality_nodes': 0}
    failures = sum(check_length_exhaustive(bits, totals) for bits in range(first_bits, max_bits + 1))
    print('exhaustive check: bits %d..%d, 2-adic pruned subtrees %d, exact 5-adic pruned subtrees %d, '
          'boundary-equality nodes %d, failures %d' % (first_bits, max_bits, totals['two_adic_pruned'],
                                                        totals['dual_pruned'], totals['equality_nodes'], failures))
    return failures == 0


def check_mod11(max_digits):
    bad = 0
    for digits in range(2, max_digits + 1, 2):
        half = digits // 2
        for left in range(10 ** (half - 1), 10 ** half):
            text = str(left)
            if int(text + text[::-1]) % 11:
                bad += 1
    print('mod 11: even-length palindromes up to %d digits not divisible by 11: %d' % (max_digits, bad))
    return bad == 0


def check_window(trials):
    """For random masks and lambda, every subset sum y satisfies (lambda * y + negabs) mod N <= span."""
    generator = random.Random(2)
    bad = 0
    for _ in range(trials):
        modulus = 5 ** generator.randrange(2, 8)
        masks = [generator.randrange(1, 10 ** 6) for _ in range(generator.randrange(1, 7))]
        multiplier = generator.randrange(modulus)
        negative = positive = 0
        for mask in masks:
            value = multiplier * mask % modulus
            if 2 * value >= modulus:
                negative += modulus - value
            else:
                positive += value
        span, negabs = positive + negative, negative % modulus
        if span >= modulus:
            continue
        for subset in range(1 << len(masks)):
            total = sum(mask for index, mask in enumerate(masks) if subset >> index & 1)
            if (multiplier * total + negabs) % modulus > span:
                bad += 1
    print('window lemma: random trials %d, failures %d' % (trials, bad))
    return bad == 0


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    structural = int(arguments[0]) if len(arguments) > 0 else 512
    exhaustive = int(arguments[1]) if len(arguments) > 1 else 84
    results = [check_structure(structural), check_prefix_random(PREFIX_TRIALS), check_mod11(MOD11_DIGITS),
               check_window(WINDOW_TRIALS), check_exhaustive(exhaustive)]
    print('ALL OK' if all(results) else 'FAILURES')
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
