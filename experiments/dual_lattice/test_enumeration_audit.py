"""Engine-free tests of the enumeration audit (enumeration_tree, enumeration_checks).

The audited search is MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT) as
ported to src/dual. These tests run no binary: they feed the checks synthetic searches built over the Python tree,
both faithful ones (must pass) and faulty ones (must fail), so every check is seen to fail at least once.
"""

import unittest

from experiments.dual_lattice import enumeration_checks as checks
from experiments.dual_lattice import orbits
from experiments.dual_lattice.enumeration_tree import (MASK64, TreeError, build_tree, linear, mix, node_hash)


def simulate(tree, decide):
    """A faithful search of the Python tree: returns node lines (depth, lo, outcome) in DFS order."""
    nodes = []

    def visit(lo, level):
        for child in tree.children(lo, level):
            outcome = decide(level + 1, child)
            nodes.append((level + 1, child, outcome))
            if outcome == 'descended':
                visit(child, level + 1)

    visit(tree.forced, 0)
    return nodes


def pseudo_random_decision(tree):
    """Each inner node keeps on average 1.5 unpruned children (a tree of a few hundred nodes at B = 120); the rest
    are split between the two prune rules. Leaves are rejected unless they are decimal palindromes."""
    def decide(depth, lo):
        if depth == tree.depth_max:
            return 'accept' if str(lo) == str(lo)[::-1] else 'leaf_reject'
        slots = 2 * tree.fan_out(depth - 1)
        roll = node_hash(tree.bit_length, depth, lo) % slots
        return 'descended' if roll < 3 else 'dual' if roll % 2 else 'two_adic'
    return decide


def audit_of(tree, nodes, with_counts=True):
    audit = checks.LengthAudit(tree.bit_length, tree.depth_max, 0)
    audit.nodes = list(nodes)
    for depth in range(1, tree.depth_max + 1):
        audit.records[depth] = checks.record_from_nodes(
            tree.bit_length, depth, [(lo, outcome) for node_depth, lo, outcome in nodes if node_depth == depth])
    if with_counts:
        records = audit.records.values()
        audit.counts = {'nodes': sum(record.examined for record in records),
                        'prunes': sum(record.prunes() for record in records),
                        'leaves': sum(record.accept for record in records),
                        'hits': sorted(lo for depth, lo, outcome in nodes if outcome == 'accept'),
                        'complete': True, 'shard': None}
    return audit


def all_failures(tree, audit):
    return checks.conservation_failures(tree, audit), checks.exhaustive_failures(tree, audit)


class TreeDefinitionTests(unittest.TestCase):
    def test_orbits_match_the_separate_construction_in_orbits_py(self):
        for bits in range(1, 260):
            tree = build_tree(bits)
            free = orbits.free_orbits(bits)
            self.assertEqual(sorted(mask for level in tree.level_orbits for mask in level),
                             sorted(orbit.mask for orbit in free), bits)
            for orbit in free:
                self.assertIn(orbit.mask, tree.level_orbits[orbit.level], bits)

    def test_fan_out_follows_the_leading_digit_families(self):
        """Lemma A: B mod 4 in {3, 0} has 2 level-0 children and 4 per deeper level; {1, 2} has 1 and 2."""
        for bits in range(9, 513):
            tree = build_tree(bits)
            wide = bits % 4 in (3, 0)
            self.assertEqual(tree.fan_out(0), 2 if wide else 1, bits)
            for level in range(1, tree.depth_max):
                self.assertEqual(tree.fan_out(level), 4 if wide else 2, (bits, level))

    def test_forced_orbit_holds_the_top_bit_and_bit_zero(self):
        for bits in range(1, 513):
            tree = build_tree(bits)
            self.assertTrue(tree.forced >> (bits - 1) & 1 and tree.forced & 1, bits)
            self.assertLess(tree.forced, 1 << bits)

    def test_rejects_non_positive_lengths(self):
        with self.assertRaises(TreeError):
            build_tree(0)

    def test_children_are_distinct_and_keep_their_parent_bits(self):
        tree = build_tree(120)
        for level in range(tree.depth_max):
            children = tree.children(tree.forced, level)
            self.assertEqual(len(set(children)), tree.fan_out(level))
            self.assertTrue(all(child & tree.forced == tree.forced for child in children))

    def test_fingerprints_match_the_native_values(self):
        """Pinned from `tripal_dual_cpu_audit 3 3 --dump-nodes`: B=10, d=1 holds the single node lo=0x303."""
        self.assertEqual(node_hash(10, 1, 0x303), 0x2A205D2B8A362429)
        self.assertEqual(linear(0x303), 0x085AA51DCAC2760D)
        self.assertEqual(mix(0), 0xE220A8397B1DCDAF)

    def test_linear_fingerprint_is_additive_on_disjoint_bits(self):
        tree = build_tree(512)
        lo = tree.forced
        for level in range(tree.depth_max):
            delta = tree.deltas(level)[-1]
            self.assertEqual(linear(lo + delta), (linear(lo) + linear(delta)) & MASK64)
            lo += delta


class FaithfulSearchTests(unittest.TestCase):
    def test_faithful_searches_pass_every_check(self):
        for bits in list(range(1, 90)) + [117, 118, 119, 120]:
            tree = build_tree(bits)
            audit = audit_of(tree, simulate(tree, pseudo_random_decision(tree)))
            self.assertEqual(all_failures(tree, audit), ([], []), bits)

    def test_search_without_pruning_examines_the_whole_tree(self):
        tree = build_tree(48)
        audit = audit_of(tree, simulate(tree, lambda depth, lo: 'descended' if depth < tree.depth_max else 'leaf_reject'))
        self.assertEqual(all_failures(tree, audit), ([], []))
        self.assertEqual(audit.records[tree.depth_max].examined, 2 ** sum(len(level) for level in tree.level_orbits))


class FaultDetectionTests(unittest.TestCase):
    """Negative controls: each kind of enumeration fault must be reported."""

    def setUp(self):
        self.tree = build_tree(120)
        self.nodes = simulate(self.tree, pseudo_random_decision(self.tree))

    def index_of(self, depth, outcome='descended'):
        return next(index for index, node in enumerate(self.nodes) if node[0] == depth and node[2] == outcome)

    def drop_subtree(self, index):
        """Remove a node and everything below it, as a dropped frontier item or resumed item would."""
        depth, lo, _ = self.nodes[index]
        end = index + 1
        while end < len(self.nodes) and self.nodes[end][0] > depth:
            end += 1
        return self.nodes[:index] + self.nodes[end:], self.nodes[index:end]

    def test_dropped_subtree_below_an_examined_node_is_reported(self):
        """A frontier item lost after the host counted it: its children are missing."""
        index = self.index_of(5)
        _, subtree = self.drop_subtree(index)
        nodes = [node for node in self.nodes if node not in subtree[1:]]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertTrue(any('d=6: examined' in failure for failure in conservation), conservation)
        self.assertTrue(any('never examined' in failure for failure in exhaustive), exhaustive)

    def test_subtree_run_twice_is_reported(self):
        index = self.index_of(5)
        _, subtree = self.drop_subtree(index)
        nodes = self.nodes + subtree[1:]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertTrue(any('(+' in failure for failure in conservation), conservation)
        self.assertTrue(any('more than once' in failure for failure in exhaustive), exhaustive)

    def test_single_missing_child_is_reported(self):
        index = self.index_of(7, 'two_adic')
        nodes = self.nodes[:index] + self.nodes[index + 1:]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertTrue(any('d=7: examined' in failure and '(-1)' in failure for failure in conservation))
        self.assertTrue(exhaustive)

    def test_count_preserving_swap_is_caught_by_the_linear_fingerprint(self):
        """One child dropped and a sibling examined twice: every count is right, the node set is not."""
        index = self.index_of(7, 'two_adic')
        sibling = next(node for node in self.nodes if node[0] == 7 and node[2] == 'two_adic' and node != self.nodes[index])
        nodes = self.nodes[:index] + [sibling] + self.nodes[index + 1:]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertFalse(any('examined' in failure and 'expected fan_out' in failure for failure in conservation))
        self.assertTrue(any('linear fingerprint' in failure for failure in conservation), conservation)
        self.assertTrue(any('more than once' in failure for failure in exhaustive))

    def test_node_that_is_not_a_child_of_an_unpruned_node_is_reported(self):
        index = self.index_of(7, 'two_adic')
        depth, lo, outcome = self.nodes[index]
        stranger = lo ^ (1 << (4 * 7 + 1))     # a site of digit 7: the same depth, never a child here
        nodes = self.nodes[:index] + [(depth, stranger, outcome)] + self.nodes[index + 1:]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertTrue(conservation)
        self.assertTrue(any('not children of an unpruned node' in failure for failure in exhaustive), exhaustive)

    def test_child_of_a_pruned_node_is_reported(self):
        index = self.index_of(5, 'two_adic')
        depth, lo, _ = self.nodes[index]
        intruder = (depth + 1, self.tree.children(lo, depth)[0], 'two_adic')
        nodes = self.nodes[:index + 1] + [intruder] + self.nodes[index + 1:]
        conservation, exhaustive = all_failures(self.tree, audit_of(self.tree, nodes))
        self.assertTrue(conservation)
        self.assertTrue(any('not children of an unpruned node' in failure for failure in exhaustive))

    def test_records_that_disagree_with_the_node_lines_are_reported(self):
        audit = audit_of(self.tree, self.nodes)
        record = audit.records[4]
        audit.records[4] = checks.DepthRecord(**{**record.__dict__, 'hash_xor': record.hash_xor ^ 1})
        self.assertTrue(any('differs from the node lines' in failure for failure in checks.exhaustive_failures(self.tree, audit)))

    def test_length_line_totals_must_equal_the_depth_records(self):
        audit = audit_of(self.tree, self.nodes)
        audit.counts['nodes'] += 1
        self.assertTrue(any('length line nodes' in failure for failure in checks.conservation_failures(self.tree, audit)))

    def test_missing_depth_record_and_wrong_depth_max_are_reported(self):
        audit = audit_of(self.tree, self.nodes)
        audit.depth_max += 1
        del audit.records[3]
        failures = checks.conservation_failures(self.tree, audit)
        self.assertTrue(any('depth_max' in failure for failure in failures))
        self.assertTrue(any('no depth records' in failure for failure in failures))

    def test_wrong_leaf_outcomes_are_reported(self):
        tree = build_tree(24)
        every = simulate(tree, lambda depth, lo: 'descended' if depth < tree.depth_max else 'accept')
        self.assertTrue(any(str(lo) != str(lo)[::-1] for depth, lo, outcome in every if outcome == 'accept'))
        nodes = every
        self.assertTrue(any('is not a decimal palindrome' in failure
                            for failure in checks.exhaustive_failures(tree, audit_of(tree, nodes))))


class HitListTests(unittest.TestCase):
    def setUp(self):
        self.tree = build_tree(3)      # B=3 has two hits, 5 and 7
        self.nodes = simulate(self.tree, lambda depth, lo: 'descended' if depth < self.tree.depth_max
                              else 'accept' if str(lo) == str(lo)[::-1] else 'leaf_reject')
        self.audit = audit_of(self.tree, self.nodes)
        self.assertGreaterEqual(len(self.audit.counts['hits']), 2)

    def test_hit_order_does_not_matter_between_engines(self):
        """The CPU lists hits in search order, the GPU ascending."""
        other = audit_of(self.tree, self.nodes)
        other.counts['hits'] = list(reversed(other.counts['hits']))
        self.assertEqual(checks.record_differences('order', self.audit, other), [])

    def test_listed_hits_must_be_the_accepted_leaves(self):
        self.assertEqual(checks.exhaustive_failures(self.tree, self.audit), [])
        self.audit.counts['hits'] = self.audit.counts['hits'][:-1] + [self.audit.counts['hits'][-1] + 2]
        failures = checks.exhaustive_failures(self.tree, self.audit)
        self.assertTrue(any('hits' in failure and 'accepted leaves' in failure for failure in failures), failures)


class ShardAndCutTests(unittest.TestCase):
    def setUp(self):
        self.tree = build_tree(119)
        self.nodes = simulate(self.tree, pseudo_random_decision(self.tree))
        self.whole = audit_of(self.tree, self.nodes)

    def shards(self, count):
        return [audit_of(self.tree, self.nodes[index::count]) for index in range(count)]

    def test_combined_shards_equal_the_whole_run(self):
        for count in (2, 3, 7):
            combined = checks.combine_shards(self.shards(count))[119]
            self.assertEqual(checks.record_differences('shards', self.whole, combined), [])
            self.assertEqual(all_failures(self.tree, combined), ([], []))

    def test_a_missing_shard_is_reported(self):
        combined = checks.combine_shards(self.shards(3)[:2])[119]
        self.assertTrue(checks.record_differences('shards', self.whole, combined))
        self.assertTrue(checks.conservation_failures(self.tree, combined))

    def test_shard_counted_twice_is_reported(self):
        parts = self.shards(3)
        combined = checks.combine_shards(parts + parts[1:2])[119]
        self.assertTrue(checks.conservation_failures(self.tree, combined))

    def test_cut_consistency_compares_down_to_the_shallower_cut(self):
        decide = pseudo_random_decision(self.tree)

        def after_cut(depth, lo):      # a cut at 4 changes outcomes from depth 5 on, never which nodes depth 5 holds
            outcome = decide(depth, lo)
            return 'descended' if depth == 5 and outcome == 'dual' else outcome
        first, second = audit_of(self.tree, self.nodes), audit_of(self.tree, simulate(self.tree, after_cut))
        first.cut, second.cut = 12, 4
        self.assertEqual(checks.cut_consistency_failures('cut', first, second, self.tree.depth_max), [])
        self.assertTrue(checks.record_differences('cut', first, second))
        second.cut = 3          # claimed shallower cut: depth 4 must then hold the same nodes, depth 4 is equal
        self.assertEqual(checks.cut_consistency_failures('cut', first, second, self.tree.depth_max), [])
        second.cut = 5          # depth 5 outcomes differ although both cuts are deeper: reported
        self.assertTrue(checks.cut_consistency_failures('cut', first, second, self.tree.depth_max))


class ParseTests(unittest.TestCase):
    TEXT = '\n'.join([
        'attempt B=10 cut=2',
        'node B=10 d=1 lo=999 outcome=descend',
        'attempt B=10 cut=2',
        'node B=10 d=1 lo=303 outcome=descend',
        'node B=10 d=2 lo=303 outcome=leaf_reject',
        'node B=10 d=2 lo=333 outcome=leaf_reject',
        'HIT 5',
        'length B=10 nodes=3 prunes=2 leaves=0 hits= complete=1 cut=2 shard=0/1',
        'audit B=10 depth_max=2 cut=2',
        'depth B=10 d=1 examined=1 descended=1 dual=0 two_adic=0 leaf_reject=0 accept=0 hash_xor=2a205d2b8a362429 '
        'hash_sum=2a205d2b8a362429 linear_examined=085aa51dcac2760d linear_descended=085aa51dcac2760d',
        'depth B=10 d=2 examined=2 descended=0 dual=0 two_adic=0 leaf_reject=2 accept=0 hash_xor=421f3b2b53d4e9be '
        'hash_sum=7c60c3549be8f23e linear_examined=76d4d502ab1b7cea linear_descended=0000000000000000',
        'frontier B=10 depth=0 subtrees=1 launches=1 overflow_reruns=0'])

    def test_native_output_parses_and_passes(self):
        audit = checks.parse_output(self.TEXT)[10]
        self.assertEqual(audit.nodes, [(1, 0x303, 'descended'), (2, 0x303, 'leaf_reject'), (2, 0x333, 'leaf_reject')])
        self.assertEqual((audit.depth_max, audit.cut, audit.counts['nodes'], audit.counts['shard']), (2, 2, 3, '0/1'))
        self.assertEqual(all_failures(build_tree(10), audit), ([], []))

    def test_repeated_depth_and_malformed_lines_are_errors(self):
        with self.assertRaises(checks.AuditFormatError):
            checks.parse_output(self.TEXT + '\n' + self.TEXT.splitlines()[-2])
        with self.assertRaises(checks.AuditFormatError):
            checks.parse_output('depth B=10 d=1 examined=x')


if __name__ == '__main__':
    unittest.main()
