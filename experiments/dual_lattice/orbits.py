"""Bit-position orbits for numbers palindromic in bases 2 and 16.

Independent construction (no code from the reference engine). A bit length B
has hex length L = ceil(B / 4) and 4 * L bit sites 0..4L-1, where site q is bit
q of the number (site 4j + t is bit t of hex digit j, digit 0 least significant).
Two involutions tie sites together:

  hex mirror     site 4j + t  <->  site 4(L-1-j) + t         (palindrome in base 16)
  binary mirror  site q       <->  site B-1-q   for q < B    (palindrome in base 2)

Orbits are the connected classes. The top bit (site B-1) is forced to 1 and the
padding sites B..4L-1 are forced to 0; an orbit touching a forced site is not
free. Each free orbit is one yes/no decision, with mask M_c = sum of 2^q.
"""

import dataclasses


class OrbitError(ValueError):
    """The bit length has no consistent palindrome assignment."""


@dataclasses.dataclass(frozen=True)
class Orbit:
    sites: tuple
    mask: int
    level: int


def hex_length(bit_length):
    return (bit_length + 3) // 4


def _find(parent, site):
    while parent[site] != site:
        parent[site] = parent[parent[site]]
        site = parent[site]
    return site


def _union(parent, first, second):
    root_first, root_second = _find(parent, first), _find(parent, second)
    if root_first != root_second:
        parent[max(root_first, root_second)] = min(root_first, root_second)


def site_level(site, length):
    """Hex-digit depth of a site: distance of its digit from the nearer end."""
    digit = site // 4
    return min(digit, length - 1 - digit)


def free_orbits(bit_length):
    """Free orbits for the bit length, ordered by their lowest site.

    Raises OrbitError when the top bit shares an orbit with a padding site.
    """
    if bit_length < 1:
        raise OrbitError('bit length must be positive')
    length = hex_length(bit_length)
    site_count = 4 * length
    parent = list(range(site_count))
    for site in range(site_count):
        _union(parent, site, 4 * (length - 1 - site // 4) + site % 4)
    for site in range(bit_length):
        _union(parent, site, bit_length - 1 - site)
    members = {}
    for site in range(site_count):
        members.setdefault(_find(parent, site), []).append(site)
    top_root = _find(parent, bit_length - 1)
    padding_roots = {_find(parent, site) for site in range(bit_length, site_count)}
    if top_root in padding_roots:
        raise OrbitError('top bit shares an orbit with a padding site')
    result = []
    for root in sorted(members, key=lambda key: members[key][0]):
        if root == top_root or root in padding_roots:
            continue
        sites = tuple(members[root])
        result.append(Orbit(sites, sum(1 << site for site in sites),
                            min(site_level(site, length) for site in sites)))
    return result


def undecided_count(orbits, depth):
    """Free orbits whose first level is deeper than the given depth."""
    return sum(1 for orbit in orbits if orbit.level > depth)


def expected_free_orbit_count(bit_length):
    """Closed form for the free orbit count of a consistent bit length."""
    length = hex_length(bit_length)
    if bit_length % 4 in (0, 3):
        return 2 * ((length + 1) // 2) - 1
    return (length + 1) // 2 - 1
