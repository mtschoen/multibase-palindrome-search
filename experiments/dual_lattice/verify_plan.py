"""Independent verifier for dual-lattice plans dumped from MuditAtrey's engine.

The plan format comes from the plan-dump patch to MuditAtrey's
palindromes-2-10-16 (https://github.com/MuditAtrey/palindromes-2-10-16, MIT,
pinned c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21, function dual_build in
engine/src/search.c). This module does not use his code: it rebuilds the orbit
masks itself (orbits.py) and re-derives every window from first principles.

For a level d the undecided orbits are the free orbits first assigned deeper
than d. For a window with multiplier lambda modulo N = 5^K, put
v_c = lambda * M_c mod N centred into (-N/2, N/2], neg = sum of the negative
v_c and pos = sum of the positive v_c. A subset sum q of the M_c then has
lambda * q (mod N) inside [neg, pos]; if pos - neg < N, a target outside that
window is provably unreachable. The verifier requires pos - neg == span < N and
(-neg) mod N == negabs.

Usage: python -B -m experiments.dual_lattice.verify_plan <plan>
"""

import dataclasses
import sys

from experiments.dual_lattice import orbits

DUAL_KMAX = 109
DUAL_WINDOW_LIMIT = 128
HEADER_KEYS = ('bits', 'hex_length', 'depth_max', 'reference_sha', 'flint_version')


class PlanError(ValueError):
    """The plan is malformed or a window does not hold."""


@dataclasses.dataclass
class PlanReport:
    bit_length: int
    levels_checked: int
    windows_checked: int


def window_values(multiplier, masks, modulus):
    """Return (neg, negabs, span) for the multiplier over the orbit masks."""
    half = modulus // 2
    negative_sum = positive_sum = 0
    for mask in masks:
        value = multiplier * mask % modulus
        if value > half:
            value -= modulus
        if value < 0:
            negative_sum += value
        else:
            positive_sum += value
    return negative_sum, (-negative_sum) % modulus, positive_sum - negative_sum


def _split_pairs(text):
    pairs = []
    for line_number, line in enumerate(text.splitlines(), 1):
        fields = line.split()
        if fields:
            pairs.append((line_number, fields))
    return pairs


def _expect(pairs, position, key, count=1):
    if position >= len(pairs):
        raise PlanError('plan ends early, expected %s' % key)
    line_number, fields = pairs[position]
    if fields[0] != key or len(fields) != count + 1:
        raise PlanError('line %d: expected "%s" with %d value(s)' % (line_number, key, count))
    return fields[1:]


def _integer(text, line_context):
    try:
        return int(text)
    except ValueError:
        raise PlanError('%s: not an integer: %r' % (line_context, text)) from None


def verify_plan(path):
    with open(path, 'rb') as handle:
        return verify_plan_bytes(handle.read())


def verify_plan_bytes(data):
    """Verify plan bytes already in memory, so a caller can hash and verify the very same bytes."""
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise PlanError('plan is not UTF-8: %s' % error) from None
    pairs = _split_pairs(text)
    position = 0
    header = {}
    for key in HEADER_KEYS:
        header[key] = _expect(pairs, position, key)[0]
        position += 1
    bit_length = _integer(header['bits'], 'bits')
    try:
        free = orbits.free_orbits(bit_length)
    except orbits.OrbitError as error:
        raise PlanError('bits %d: %s' % (bit_length, error)) from None
    length = orbits.hex_length(bit_length)
    if _integer(header['hex_length'], 'hex_length') != length:
        raise PlanError('hex_length %s does not match bits %d' % (header['hex_length'], bit_length))
    depth_max = _integer(header['depth_max'], 'depth_max')
    if depth_max != (length + 1) // 2:
        raise PlanError('depth_max %d does not match hex_length %d' % (depth_max, length))

    levels_checked = windows_checked = 0
    previous_depth = 0
    while position < len(pairs) and pairs[position][1][0] == 'level':
        depth = _integer(_expect(pairs, position, 'level')[0], 'level')
        exponent = _integer(_expect(pairs, position + 1, 'modulus_exponent')[0], 'modulus_exponent')
        undecided = _integer(_expect(pairs, position + 2, 'undecided')[0], 'undecided')
        position += 3
        where = 'level %d' % depth
        if not previous_depth < depth < depth_max:
            raise PlanError('%s: levels must increase and stay below depth_max %d' % (where, depth_max))
        previous_depth = depth
        if not 2 <= exponent <= DUAL_KMAX:
            raise PlanError('%s: modulus_exponent %d outside 2..%d' % (where, exponent, DUAL_KMAX))
        masks = [orbit.mask for orbit in free if orbit.level > depth]
        if undecided != len(masks):
            raise PlanError('%s: undecided %d, recomputed %d' % (where, undecided, len(masks)))
        modulus = 5 ** exponent
        window_index = 0
        previous_span = 0
        while position < len(pairs) and pairs[position][1][0] == 'window':
            multiplier, negabs, span = (_integer(text, '%s window %d' % (where, window_index))
                                        for text in _expect(pairs, position, 'window', 3))
            position += 1
            here = '%s window %d' % (where, window_index)
            if window_index >= DUAL_WINDOW_LIMIT:
                raise PlanError('%s: more than %d windows' % (here, DUAL_WINDOW_LIMIT))
            if not 0 <= multiplier < modulus:
                raise PlanError('%s: lambda outside [0, 5^%d)' % (here, exponent))
            _, expected_negabs, expected_span = window_values(multiplier, masks, modulus)
            if expected_span >= modulus:
                raise PlanError('%s: wide window, span %d >= 5^%d' % (here, expected_span, exponent))
            if span != expected_span:
                raise PlanError('%s: span %d, recomputed %d' % (here, span, expected_span))
            if negabs != expected_negabs:
                raise PlanError('%s: negabs %d, recomputed %d' % (here, negabs, expected_negabs))
            if span < previous_span:
                raise PlanError('%s: windows must be ordered tightest first' % here)
            previous_span = span
            window_index += 1
            windows_checked += 1
        if window_index == 0:
            raise PlanError('%s: no windows' % where)
        levels_checked += 1
    _expect(pairs, position, 'end', 0)
    if position + 1 != len(pairs):
        raise PlanError('line %d: content after end' % pairs[position + 1][0])
    return PlanReport(bit_length, levels_checked, windows_checked)


def main(arguments):
    if len(arguments) != 1:
        print('usage: python -B -m experiments.dual_lattice.verify_plan <plan>', file=sys.stderr)
        return 2
    try:
        report = verify_plan(arguments[0])
    except PlanError as error:
        print('PLAN INVALID: %s' % error, file=sys.stderr)
        return 1
    print('bits %d: levels_checked %d windows_checked %d'
          % (report.bit_length, report.levels_checked, report.windows_checked))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
