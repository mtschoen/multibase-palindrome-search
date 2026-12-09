"""Independent definition of the search tree of the dual-lattice search, for the enumeration audit.

The audited search is MuditAtrey's certified search for numbers palindromic in bases 2, 10 and 16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `hexdfs` in engine/src/search.c), ported to src/dual.
This module shares no code with those sources and does not import orbits.py: it derives the tree from the
definitions alone, with Python integers, so that the audit does not trust the code it audits. (A test compares its
orbits with orbits.py, which is also an independent construction.)

Definitions (docs/VERIFICATION.md, "Soundness of the dual-lattice search prunes", Lemma A and Lemma E):
- Bit length B, hex length L = ceil(B/4), sites 0..4L-1 (site q is bit q; site 4j+t is bit t of hex digit j).
- Sites are tied by the hex mirror 4j+t <-> 4(L-1-j)+t and the binary mirror q <-> B-1-q (q < B). The connected
  classes are orbits. The orbit of the top bit B-1 is forced to 1 (its mask is F), orbits of padding sites
  B..4L-1 are forced to 0, and every other orbit is free: one yes/no decision.
- The level of a site is min(j, L-1-j); an orbit's level is the least level of its sites. There are
  depth_max = ceil(L/2) levels.
- A node at depth d fixes every free orbit of level < d. Its identity is lo = F + the masks of the orbits it set
  to 1 (lo determines the hex digits fixed at both ends). The root is depth 0 with lo = F; it is not a node.
- The children of a node at depth d are the 2^f assignments of the f free orbits of level d: lo + delta for every
  subset sum delta of their masks. Nodes at depth depth_max are leaves (complete numbers).

So the fan-out depends only on the level, never on the node: every unpruned node at depth d has exactly
fan_out(d) = 2^f_d children. That is what makes the per-depth conservation check possible from counts alone.

Fingerprints (must match src/dual/depth_stats.h bit for bit):
  mix      splitmix64 finalizer with the golden-ratio increment
  hash     state = mix(B * 2^32 + depth); for each of lo's eight little-endian 64-bit words w: state = mix(state ^ w)
  linear   sum over lo's sixteen 32-bit limbs l_i of l_i * (mix(i) | 1), mod 2^64
"""

import dataclasses
import itertools

MASK64 = (1 << 64) - 1
WIDE_LIMBS = 16          # the native value width: 16 limbs of 32 bits


class TreeError(ValueError):
    """The bit length has no consistent palindrome assignment."""


def mix(value):
    value = (value + 0x9E3779B97F4A7C15) & MASK64
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & MASK64
    return value ^ (value >> 31)


def node_hash(bit_length, depth, lo):
    state = mix(((bit_length << 32) | depth) & MASK64)
    for word in range(WIDE_LIMBS // 2):
        state = mix(state ^ ((lo >> (64 * word)) & MASK64))
    return state


LIMB_WEIGHTS = tuple(mix(limb) | 1 for limb in range(WIDE_LIMBS))


def linear(lo):
    return sum(((lo >> (32 * limb)) & 0xFFFFFFFF) * LIMB_WEIGHTS[limb] for limb in range(WIDE_LIMBS)) & MASK64


def _components(site_count, neighbours):
    """Connected components of the graph on sites 0..site_count-1, each a sorted tuple."""
    seen = [False] * site_count
    components = []
    for start in range(site_count):
        if seen[start]:
            continue
        seen[start] = True
        stack, members = [start], []
        while stack:
            site = stack.pop()
            members.append(site)
            for other in neighbours(site):
                if not seen[other]:
                    seen[other] = True
                    stack.append(other)
        components.append(tuple(sorted(members)))
    return components


@dataclasses.dataclass(frozen=True)
class Tree:
    bit_length: int
    hex_length: int
    depth_max: int
    forced: int                 # F: mask of the orbit of the top bit
    level_orbits: tuple         # level -> tuple of free orbit masks first decided at that level

    def deltas(self, level):
        """The children's additions at a level: every subset sum of the level's free orbit masks."""
        masks = self.level_orbits[level]
        return [sum(chosen) for count in range(len(masks) + 1) for chosen in itertools.combinations(masks, count)]

    def fan_out(self, level):
        return 1 << len(self.level_orbits[level])

    def delta_linear_sum(self, level):
        return sum(linear(delta) for delta in self.deltas(level)) & MASK64

    def children(self, lo, level):
        return [lo + delta for delta in self.deltas(level)]


def build_tree(bit_length):
    if bit_length < 1:
        raise TreeError('bit length must be positive')
    length = (bit_length + 3) // 4
    site_count = 4 * length

    def neighbours(site):
        result = [4 * (length - 1 - site // 4) + site % 4]
        if site < bit_length:
            result.append(bit_length - 1 - site)
        return result

    def level_of(site):
        digit = site // 4
        return min(digit, length - 1 - digit)

    depth_max = (length + 1) // 2
    forced, levels = None, [[] for _ in range(depth_max)]
    for component in _components(site_count, neighbours):
        mask = sum(1 << site for site in component)
        padded = component[-1] >= bit_length
        if bit_length - 1 in component:
            if padded:
                raise TreeError('B=%d: the top bit shares an orbit with a padding site' % bit_length)
            forced = mask
        elif not padded:
            levels[min(level_of(site) for site in component)].append(mask)
    return Tree(bit_length, length, depth_max, forced, tuple(tuple(sorted(masks)) for masks in levels))


def is_decimal_palindrome(value):
    text = str(value)
    return text == text[::-1]
