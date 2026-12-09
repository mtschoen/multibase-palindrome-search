"""Checks of the enumeration audit: parse the per-depth records the search prints with --depth-stats (and the node
lines of --dump-nodes), and check them against the independent tree of enumeration_tree.py.

The audited search is MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT;
`hexdfs` in engine/src/search.c), ported to src/dual; the record format is documented in src/dual/audit.h. This
module shares no code with the C sources. Every check returns a list of failure strings; an empty list is a pass.

1. conservation_failures: for every depth d, the examined nodes at depth d+1 number exactly fan_out(d) times the
   unpruned inner nodes at depth d, and their linear fingerprint is exactly what those parents' children sum to.
   fan_out(d) and the children's additions come from enumeration_tree, never from the binary.
2. exhaustive_failures: replays the native prune decisions (node lines) over a tree enumerated in Python and
   requires every child of every unpruned node to be examined exactly once and nothing else to be examined; the
   per-depth records must equal the ones recomputed from that enumeration.
3. record_differences / cut_consistency_failures: equality of records across configurations that must visit the
   same tree (CPU and GPU, shards combined, buffer sizes, frontier depths), and the part that must still agree
   between different task cuts.
"""

import dataclasses

from experiments.dual_lattice.enumeration_tree import MASK64, is_decimal_palindrome, linear, node_hash

OUTCOMES = ('descended', 'dual', 'two_adic', 'leaf_reject', 'accept')
NODE_OUTCOMES = {'descend': 'descended', 'dual': 'dual', 'two_adic': 'two_adic', 'leaf_reject': 'leaf_reject',
                 'accept': 'accept'}
FINGERPRINTS = ('hash_xor', 'hash_sum', 'linear_examined', 'linear_descended')


class AuditFormatError(ValueError):
    """Output that does not follow the record format of src/dual/audit.h."""


@dataclasses.dataclass(frozen=True)
class DepthRecord:
    examined: int = 0
    descended: int = 0
    dual: int = 0
    two_adic: int = 0
    leaf_reject: int = 0
    accept: int = 0
    hash_xor: int = 0
    hash_sum: int = 0
    linear_examined: int = 0
    linear_descended: int = 0

    def prunes(self):
        return self.dual + self.two_adic + self.leaf_reject

    def combine(self, other):
        """The record of the union of two disjoint node sets (shards)."""
        return DepthRecord(*(getattr(self, name) + getattr(other, name) for name in ('examined', *OUTCOMES)),
                           self.hash_xor ^ other.hash_xor, (self.hash_sum + other.hash_sum) & MASK64,
                           (self.linear_examined + other.linear_examined) & MASK64,
                           (self.linear_descended + other.linear_descended) & MASK64)


@dataclasses.dataclass
class LengthAudit:
    bit_length: int
    depth_max: int = None
    cut: int = None
    records: dict = dataclasses.field(default_factory=dict)        # depth -> DepthRecord
    nodes: list = dataclasses.field(default_factory=list)          # (depth, lo, outcome name)
    counts: dict = None                                            # nodes, prunes, leaves, hits, complete, shard
    frontier: tuple = None                                         # GPU: (frontier depth, subtrees before sharding)


def _fields(line):
    return dict(field.split('=', 1) for field in line.split()[1:] if '=' in field)


def parse_output(text):
    """{bit_length: LengthAudit} from the stdout of tripal_dual_cpu or tripal_dual_cuda."""
    lengths = {}

    def length_of(values):
        bits = int(values['B'])
        return lengths.setdefault(bits, LengthAudit(bits))

    for line in text.splitlines():
        kind = line.split(' ', 1)[0]
        if kind not in ('length', 'audit', 'audit_frontier', 'depth', 'node', 'attempt'):
            continue
        try:
            values = _fields(line)
            audit = length_of(values)
            if kind == 'attempt':
                audit.nodes = []            # only the final attempt's nodes belong to the result
            elif kind == 'node':
                audit.nodes.append((int(values['d']), int(values['lo'], 16), NODE_OUTCOMES[values['outcome']]))
            elif kind == 'audit_frontier':
                audit.frontier = (int(values['depth']), int(values['total']))
            elif kind == 'audit':
                audit.depth_max, audit.cut = int(values['depth_max']), int(values['cut'])
            elif kind == 'depth':
                depth = int(values['d'])
                if depth in audit.records:
                    raise AuditFormatError('B=%d d=%d printed twice' % (audit.bit_length, depth))
                audit.records[depth] = DepthRecord(
                    *(int(values[name]) for name in ('examined', *OUTCOMES)),
                    *(int(values[name], 16) for name in FINGERPRINTS))
            else:
                hits = [int(hit) for hit in values.get('hits', '').split(',') if hit]
                audit.counts = {'nodes': int(values['nodes']), 'prunes': int(values['prunes']),
                                'leaves': int(values['leaves']), 'hits': hits,
                                'complete': values.get('complete') == '1', 'shard': values.get('shard')}
                if 'cut' in values:
                    audit.cut = int(values['cut'])
        except (KeyError, ValueError) as error:
            raise AuditFormatError('malformed line %r (%s)' % (line, error)) from None
    return lengths


def record_from_nodes(bit_length, depth, nodes):
    """The record of one depth recomputed from (lo, outcome) pairs."""
    tallies = dict.fromkeys(OUTCOMES, 0)
    hash_xor = hash_sum = linear_examined = linear_descended = 0
    for lo, outcome in nodes:
        tallies[outcome] += 1
        value = node_hash(bit_length, depth, lo)
        hash_xor ^= value
        hash_sum += value
        linear_examined += linear(lo)
        if outcome == 'descended':
            linear_descended += linear(lo)
    return DepthRecord(len(nodes), *(tallies[name] for name in OUTCOMES), hash_xor, hash_sum & MASK64,
                       linear_examined & MASK64, linear_descended & MASK64)


def combine_shards(audits):
    """One LengthAudit per bit length from shard runs: counts add, XOR fingerprints XOR, sums add mod 2^64."""
    combined = {}
    for audit in audits:
        target = combined.setdefault(audit.bit_length, LengthAudit(audit.bit_length, audit.depth_max, audit.cut))
        for depth, record in audit.records.items():
            target.records[depth] = target.records.get(depth, DepthRecord()).combine(record)
        target.nodes.extend(audit.nodes)
        if audit.counts:
            if target.counts is None:
                target.counts = {'nodes': 0, 'prunes': 0, 'leaves': 0, 'hits': [], 'complete': True, 'shard': None}
            for name in ('nodes', 'prunes', 'leaves'):
                target.counts[name] += audit.counts[name]
            target.counts['hits'] = sorted(target.counts['hits'] + audit.counts['hits'])
            target.counts['complete'] = target.counts['complete'] and audit.counts['complete']
    return combined


def conservation_failures(tree, audit):
    """Check 1 for one whole (unsharded or combined) run of one bit length."""
    name = 'B=%d' % tree.bit_length
    failures = []
    if audit.depth_max is not None and audit.depth_max != tree.depth_max:
        failures.append('%s: binary reports depth_max %d, the tree has %d' % (name, audit.depth_max, tree.depth_max))
    missing = [depth for depth in range(1, tree.depth_max + 1) if depth not in audit.records]
    if missing:
        return failures + ['%s: no depth records for depths %s' % (name, missing)]
    parents, parent_linear = 1, linear(tree.forced)      # the root: one node, lo = F
    for depth in range(1, tree.depth_max + 1):
        record = audit.records[depth]
        where = '%s d=%d' % (name, depth)
        if record.examined != sum(getattr(record, outcome) for outcome in OUTCOMES):
            failures.append('%s: examined %d != sum of outcomes' % (where, record.examined))
        expected = tree.fan_out(depth - 1) * parents
        if record.examined != expected:
            failures.append('%s: examined %d, expected fan_out %d x %d unpruned parents = %d (%+d)'
                            % (where, record.examined, tree.fan_out(depth - 1), parents, expected,
                               record.examined - expected))
        expected_linear = (tree.fan_out(depth - 1) * parent_linear
                           + parents * tree.delta_linear_sum(depth - 1)) & MASK64
        if record.linear_examined != expected_linear:
            failures.append('%s: linear fingerprint %016x of the examined nodes is not that of the children of '
                            'the unpruned parents (%016x)' % (where, record.linear_examined, expected_linear))
        if depth < tree.depth_max and (record.leaf_reject or record.accept):
            failures.append('%s: leaf outcomes above the leaf depth' % where)
        if depth == tree.depth_max and record.descended:
            failures.append('%s: %d leaves descended' % (where, record.descended))
        parents, parent_linear = record.descended, record.linear_descended
    if audit.counts is not None:
        records = [audit.records[depth] for depth in range(1, tree.depth_max + 1)]
        totals = {'nodes': sum(record.examined for record in records),
                  'prunes': sum(record.prunes() for record in records),
                  'leaves': sum(record.accept for record in records)}
        for key, total in totals.items():
            if audit.counts[key] != total:
                failures.append('%s: length line %s=%d, depth records sum to %d' % (name, key, audit.counts[key], total))
        if len(audit.counts['hits']) != totals['leaves']:
            failures.append('%s: %d hits listed, %d accepted leaves' % (name, len(audit.counts['hits']), totals['leaves']))
    return failures


def exhaustive_failures(tree, audit):
    """Check 2: the node lines are exactly the Python tree under the binary's own prune decisions."""
    name = 'B=%d' % tree.bit_length
    failures, by_depth = [], {}
    for depth, lo, outcome in audit.nodes:
        decisions = by_depth.setdefault(depth, {})
        if lo in decisions:
            failures.append('%s d=%d: node %x examined more than once' % (name, depth, lo))
        decisions[lo] = outcome
    stray = sorted(set(by_depth) - set(range(1, tree.depth_max + 1)))
    if stray:
        failures.append('%s: node lines at depths %s outside 1..%d' % (name, stray, tree.depth_max))
    parents = [tree.forced]
    for depth in range(1, tree.depth_max + 1):
        expected = [child for parent in parents for child in tree.children(parent, depth - 1)]
        decisions = by_depth.get(depth, {})
        missing = [lo for lo in expected if lo not in decisions]
        unexpected = sorted(set(decisions) - set(expected))
        if missing:
            failures.append('%s d=%d: %d children of unpruned nodes never examined, first %x'
                            % (name, depth, len(missing), missing[0]))
        if unexpected:
            failures.append('%s d=%d: %d examined nodes are not children of an unpruned node, first %x'
                            % (name, depth, len(unexpected), unexpected[0]))
        if len(set(expected)) != len(expected):
            failures.append('%s d=%d: the Python tree repeats a child (definition error)' % (name, depth))
        visited = [(lo, decisions[lo]) for lo in expected if lo in decisions]
        if not missing and not unexpected and depth in audit.records:
            recomputed = record_from_nodes(tree.bit_length, depth, visited)
            if recomputed != audit.records[depth]:
                failures.append('%s d=%d: depth record %s differs from the node lines %s'
                                % (name, depth, audit.records[depth], recomputed))
        for lo, outcome in visited:
            if depth == tree.depth_max and outcome == 'accept' and not is_decimal_palindrome(lo):
                failures.append('%s: accepted leaf %d is not a decimal palindrome' % (name, lo))
            if depth == tree.depth_max and outcome == 'leaf_reject' and is_decimal_palindrome(lo):
                failures.append('%s: rejected leaf %d is a decimal palindrome' % (name, lo))
        parents = [lo for lo, outcome in visited if outcome == 'descended']
    accepted = sorted(lo for depth, lo, outcome in audit.nodes if outcome == 'accept')
    if audit.counts is not None and sorted(audit.counts['hits']) != accepted:
        failures.append('%s: listed hits %s are not the accepted leaves %s' % (name, sorted(audit.counts['hits']), accepted))
    return failures


def record_differences(label, reference, candidate, depths=None):
    """Failures where two whole runs of one bit length that must visit the same tree disagree (on the given depths
    only, when depths is set; the length-line totals are compared only for whole runs)."""
    failures = []
    for depth in depths or sorted(set(reference.records) | set(candidate.records)):
        left, right = reference.records.get(depth), candidate.records.get(depth)
        if left != right:
            failures.append('%s B=%d d=%d: %s != %s' % (label, reference.bit_length, depth, left, right))
    if depths is None and reference.counts and candidate.counts:
        failures += length_line_differences(label, reference, candidate)
    return failures


def length_line_differences(label, reference, candidate):
    """Failures where two runs of one bit length disagree on the length line: nodes, prunes, leaves, the hit values
    (in any order: the CPU lists them in search order, the GPU ascending) and completion."""
    if reference.counts is None or candidate.counts is None:
        return ['%s B=%d: no length line to compare' % (label, reference.bit_length)]
    failures = []
    for key in ('nodes', 'prunes', 'leaves', 'hits', 'complete'):
        left, right = reference.counts[key], candidate.counts[key]
        if key == 'hits':
            left, right = sorted(left), sorted(right)
        if left != right:
            failures.append('%s B=%d: %s %s != %s' % (label, reference.bit_length, key, left, right))
    return failures


def shard_group_failures(label, parts):
    """A shard group partitions one frontier only when every shard index 0..M-1 of one M ran exactly once per bit
    length and every shard built the same frontier (depth and subtree count before the shard filter)."""
    failures, by_length = [], {}
    for part in parts:
        by_length.setdefault(part.bit_length, []).append(part)
    for bits, members in sorted(by_length.items()):
        where = '%s B=%d' % (label, bits)
        shards = [member.counts.get('shard') if member.counts else None for member in members]
        try:
            pairs = [tuple(int(value) for value in shard.split('/')) for shard in shards]
        except (AttributeError, ValueError):
            failures.append('%s: shard labels %s' % (where, shards))
            continue
        counts = {count for _, count in pairs}
        indices = sorted(index for index, _ in pairs)
        if len(counts) != 1 or indices != list(range(next(iter(counts)))):
            failures.append('%s: shards %s do not cover 0..M-1 exactly once' % (where, sorted(shards)))
        frontiers = {member.frontier for member in members}
        if None in frontiers or len(frontiers) != 1:
            failures.append('%s: shards built different frontiers %s' % (where, [member.frontier for member in members]))
    return failures


def cut_consistency_failures(label, first, second, depth_max):
    """Two runs with task cuts c1 and c2 (0: none). A cut resets the shared prefix of the nodes entering its depth,
    which disables the dual test for their children only, so with c = min(c1, c2) (a cut of 0 counts as no cut):
    depths 1..c agree in every field, and depth c + 1 examines the same nodes (count and identity fingerprints)
    although their outcomes may differ."""
    cuts = [cut if cut else depth_max + 1 for cut in (first.cut, second.cut)]
    shallow = min(cuts + [depth_max])
    failures = record_differences(label, first, second, depths=range(1, shallow + 1))
    if shallow < depth_max:
        depth = shallow + 1
        left, right = first.records.get(depth), second.records.get(depth)
        if left is None or right is None or (left.examined, left.hash_xor, left.hash_sum, left.linear_examined) != (
                right.examined, right.hash_xor, right.hash_sum, right.linear_examined):
            failures.append('%s B=%d d=%d: the nodes examined below the cut differ: %s, %s'
                            % (label, first.bit_length, depth, left, right))
    return failures
