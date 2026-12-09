"""Self-contained tests of the independent prune oracle (no native code)."""

import io
import json
import pathlib
import random
import tempfile
import unittest

from experiments.dual_lattice import prune_oracle
from experiments.dual_lattice.oracle_orbits import build_length
from experiments.dual_lattice.oracle_rules import (
    PlanLevel, justify_prune, leading_digit_prefix, lemma_c_prefix)
from experiments.dual_lattice.oracle_test_tree import (
    TreeWalk, code_prefix, independent_prefix, make_test_plan, make_window, sibling_value)

TREE_BITS = range(5, 97)
BRUTE_FORCE_ORBITS = 12
PLAN_ROOT = pathlib.Path(__file__).resolve().parents[2] / "bin" / "dual_lattice"
PLAN_PATTERN = "*plans/**/*.plan"


def is_palindrome_in(value, base):
    digits = []
    while value:
        value, digit = divmod(value, base)
        digits.append(digit)
    return digits == digits[::-1]


def oracle_verdict(entry, plan_levels, brute_force=False):
    return justify_prune(
        entry["bits"], entry["depth"], entry["digits"], entry["rule"],
        plan_level=plan_levels.get(entry["depth"]) if entry["rule"] == "dual" else None,
        window_index=entry.get("window"), modulus_exponent=entry.get("modulus_exponent"),
        reported_prefix=entry.get("prefix"), brute_force=brute_force)


class OrbitStructureTests(unittest.TestCase):
    def test_lemma_a_for_every_bit_length(self):
        for bits in range(1, 513):
            structure = build_length(bits)
            hex_length = (bits + 3) // 4
            remainder = 4 * hex_length - bits
            self.assertEqual(structure.forced_one_sites, tuple(sorted(
                {bits - 1, 4 * (hex_length - 1), 3 - remainder, 0})), bits)
            for orbit in structure.free_orbits:
                levels = {structure.site_level(site) for site in orbit.sites}
                self.assertEqual(levels, {orbit.level}, bits)
            per_level_pair = 2 if bits % 4 in (3, 0) else 1
            for level in range(structure.depth_max):
                expected = per_level_pair - 1 if level == 0 else per_level_pair
                if level == 0 and bits <= 4:
                    expected = len(structure.free_orbits_at_level(0))
                self.assertEqual(len(structure.free_orbits_at_level(level)), expected,
                                 (bits, level))
            for level in range(structure.depth_max - 1):
                self.assertGreaterEqual(structure.width_after(level), 1, bits)
            self.assertEqual(structure.width_after(structure.depth_max - 1), 0)

    def test_free_orbits_span_exactly_the_bi_palindromes(self):
        for bits in range(1, 21):
            structure = build_length(bits)
            values = {structure.forced_one_mask}
            for orbit in structure.free_orbits:
                values |= {value + orbit.mask for value in values}
            brute = {value for value in range(1 << (bits - 1), 1 << bits)
                     if is_palindrome_in(value, 2) and is_palindrome_in(value, 16)}
            self.assertEqual(values, brute, bits)


class PrefixTests(unittest.TestCase):
    def test_oracle_prefix_dominates_lemma_c_and_holds_for_every_palindrome(self):
        generator = random.Random(7)
        for _ in range(4000):
            value = generator.randrange(1, 10 ** generator.randrange(2, 9))
            width = generator.randrange(1, max(2, value // generator.randrange(1, 50)))
            if width >= value:
                continue
            oracle = leading_digit_prefix(value, width)
            self.assertEqual(code_prefix(value, width), lemma_c_prefix(value, width))
            if (value + width) % 10:
                self.assertGreaterEqual(oracle, lemma_c_prefix(value, width), (value, width))
            if width <= 3000 and oracle > 0:
                top = str(value)[:oracle]
                for number in range(value, value + width + 1):
                    text = str(number)
                    if text == text[::-1]:
                        self.assertEqual(len(text), len(str(value)))
                        self.assertTrue(text.startswith(top), (value, width, number))


class TreeWalkTests(unittest.TestCase):
    """Own DFS for B in 5..64: every prune is justified, small subtrees are clean."""

    @classmethod
    def setUpClass(cls):
        cls.walks = {}
        for bits in TREE_BITS:
            plan_levels = make_test_plan(bits)
            cls.walks[bits] = (TreeWalk(bits, plan_levels).run(), plan_levels)

    def test_every_prune_of_the_walk_is_justified(self):
        rules = {}
        brute_forced = 0
        for bits, (walk, plan_levels) in self.walks.items():
            for entry in walk.prunes:
                brute = entry["deeper_orbits"] <= BRUTE_FORCE_ORBITS
                verdict = oracle_verdict(entry, plan_levels, brute_force=brute)
                self.assertTrue(verdict.justified, (entry, verdict, verdict.details))
                rules[entry["rule"]] = rules.get(entry["rule"], 0) + 1
                if entry["rule"] == "dual":
                    self.assertTrue(verdict.details["named_window_fires"], entry)
                    self.assertTrue(verdict.details["undecided_consistent"], entry)
                if entry.get("prefix") is not None:
                    self.assertTrue(verdict.details["reported_prefix_consistent"], entry)
                if brute and entry["rule"] != "leaf":
                    self.assertEqual(verdict.details["brute_force"]["violations"], 0)
                    brute_forced += 1
        for rule in ("two_adic", "dual", "five_adic_exact", "leaf"):
            self.assertGreater(rules.get(rule, 0), 0, (rule, rules))
        self.assertGreater(brute_forced, 100)

    def test_walk_covers_every_bi_palindrome_exactly(self):
        for bits, (walk, _) in self.walks.items():
            self.assertEqual(walk.covered, 2 ** len(walk.structure.free_orbits), bits)
            self.assertEqual(walk.hits, [], bits)

    def test_prunes_feed_through_the_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = pathlib.Path(directory)
            lines = []
            for bits in (37, 48, 61):
                walk, plan_levels = self.walks[bits]
                (folder / ("%d.plan" % bits)).write_text(
                    plan_text(bits, plan_levels), encoding="utf-8")
                for entry in walk.prunes:
                    if entry["rule"] == "five_adic_exact":
                        continue
                    record = {key: entry[key] for key in ("bits", "depth", "rule")}
                    record["digits"] = "".join("%x" % digit for digit in entry["digits"])
                    for key in ("window", "modulus_exponent", "prefix"):
                        if key in entry:
                            record[key] = entry[key]
                    lines.append(json.dumps(record))
            nodes = folder / "nodes.jsonl"
            nodes.write_text("\n".join(lines) + "\n", encoding="utf-8")
            audit = folder / "audit.jsonl"
            output = io.StringIO()
            status = prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir", directory,
                                        "--brute-force-below", "40", "--audit-file", str(audit),
                                        "--no-dump-header"], output)
            self.assertEqual(status, 0, output.getvalue())
            record = json.loads(audit.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["outcome"], "pass")
            self.assertEqual(record["counts"]["justified"], len(lines))
            self.assertEqual(sorted(record["plan_sha256"]), ["37", "48", "61"])
            self.assertGreater(record["counts"]["brute_forced"], 0)
            self.assertEqual(sorted(record["counts"]["per_bits"]), ["37", "48", "61"])

            nodes.write_text(lines[0] + "\n" + json.dumps(
                {"bits": 48, "depth": 0, "digits": "2", "rule": "two_adic"}) + "\n{bad\n",
                encoding="utf-8")
            output = io.StringIO()
            status = prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir", directory,
                                        "--audit-file", str(audit), "--no-dump-header"], output)
            self.assertEqual(status, 1)
            self.assertIn("unjustified=2", output.getvalue())
            self.assertEqual(len(audit.read_text(encoding="utf-8").splitlines()), 2)

            exact = next(entry for entry in self.walks[48][0].prunes
                         if entry["rule"] == "five_adic_exact")
            exact_record = {key: exact[key] for key in ("bits", "depth", "rule", "digits",
                                                        "modulus_exponent")}
            for content, flags, fragment in (
                    ("", ["--no-dump-header"], "no records were checked"),
                    ("\n\n", ["--no-dump-header"], "no records were checked"),
                    (lines[0] + "\n", [], "no native dump header"),
                    (json.dumps(exact_record) + "\n", ["--no-dump-header"],
                     "not a rule of the search")):
                nodes.write_text(content, encoding="utf-8")
                output = io.StringIO()
                status = prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir",
                                            directory, "--audit-file", str(audit)] + flags, output)
                self.assertEqual(status, 1, content)
                self.assertIn(fragment, output.getvalue())
            nodes.write_text("", encoding="utf-8")
            self.assertEqual(prune_oracle.main(
                ["check", "--nodes", str(nodes), "--audit-file", str(audit), "--no-dump-header",
                 "--allow-empty"], io.StringIO()), 0)

    def test_negative_control_two_adic_with_altered_digit(self):
        """Siblings of 2-adic prunes whose low bits agree, decided without the oracle."""
        refused = 0
        for bits, (walk, _) in self.walks.items():
            structure = walk.structure
            for entry in walk.prunes:
                if entry["rule"] != "two_adic":
                    continue
                depth = entry["depth"]
                child = sibling_value(structure, entry["digits"], depth, 0)
                orbits = structure.free_orbits_at_level(depth)
                parent = child - sum(orbit.mask for orbit in orbits if child & orbit.mask)
                for choice in range(1 << len(orbits)):
                    sibling = parent + sum(orbit.mask for index, orbit in enumerate(orbits)
                                           if (choice >> index) & 1)
                    shared = independent_prefix(sibling, structure.width_after(depth))
                    if shared == 0:
                        continue
                    compared = min(shared, 4 * (depth + 1))
                    if (int(str(sibling)[:shared][::-1]) - sibling) % (1 << compared):
                        continue
                    digits = [(sibling >> (4 * digit)) & 15 for digit in range(depth + 1)]
                    self.assertFalse(justify_prune(bits, depth, digits, "two_adic").justified)
                    refused += 1
        self.assertGreater(refused, 10)

    def test_negative_control_straddling_interval(self):
        found = 0
        for bits, (walk, _) in self.walks.items():
            for depth, value, _ in walk.descended:
                width = walk.structure.width_after(depth)
                if len(str(value)) != len(str(value + width)):
                    verdict = justify_prune(bits, depth, walk.digits_of(value, depth), "two_adic")
                    self.assertFalse(verdict.justified)
                    self.assertIn("no decimal prefix", verdict.reason)
                    found += 1
        self.assertGreater(found, 0)

    def test_negative_control_dual_windows(self):
        checked = 0
        for bits, (walk, plan_levels) in self.walks.items():
            for entry in walk.prunes:
                if entry["rule"] != "dual" or checked >= 30:
                    continue
                level = plan_levels[entry["depth"]]
                modulus = 5 ** level.modulus_exponent
                lambda_value, negabs, span = level.windows[entry["window"]]
                masks = walk.structure.masks_deeper_than(entry["depth"])
                exact_span = make_window(lambda_value, masks, modulus)[2]
                altered_windows = {
                    "span enlarged": (lambda_value, negabs, modulus - 1),
                    "lambda altered": ((lambda_value + 1) % modulus, negabs, span),
                    "negabs inconsistent": (lambda_value, (negabs + 1) % modulus, span),
                    "span below pos plus neg": (lambda_value, negabs, exact_span - 1),
                }
                for label, window in altered_windows.items():
                    if label == "lambda altered" and window == make_window(
                            window[0], masks, modulus):
                        continue
                    single = PlanLevel(level.level, level.modulus_exponent, level.undecided,
                                       [window])
                    verdict = justify_prune(bits, entry["depth"], entry["digits"], "dual",
                                            plan_level=single, window_index=0)
                    self.assertFalse(verdict.justified, (label, entry, verdict.details))
                checked += 1
        self.assertGreater(checked, 0)


class NegativeControlTests(unittest.TestCase):
    def test_triple_palindromes_are_never_justified_leaf_prunes(self):
        triples = [value for value in range(1, 1 << 16)
                   if is_palindrome_in(value, 2) and is_palindrome_in(value, 10)
                   and is_palindrome_in(value, 16)]
        self.assertEqual(triples, [1, 3, 5, 7, 9])
        for value in triples:
            bits = value.bit_length()
            verdict = justify_prune(bits, 0, [value], "leaf")
            self.assertFalse(verdict.justified, value)
            self.assertIn("decimal palindrome", verdict.reason)
            self.assertFalse(justify_prune(bits, 0, [value], "two_adic").justified)

    def test_malformed_nodes_are_refused(self):
        cases = [
            (64, 0, [2], "two_adic", "forced"),
            (63, 0, [1], "two_adic", "forced"),
            (64, 1, [9, 3], "two_adic", "not constant"),
            (64, 1, [9], "two_adic", "digits for depth"),
            (64, 8, [9] * 9, "leaf", "depth"),
            (64, 0, "g", "two_adic", "unreadable"),
            (513, 0, [1], "leaf", "bit length"),
            (64, 0, [9], "bogus", "unknown rule"),
        ]
        for bits, depth, digits, rule, fragment in cases:
            verdict = justify_prune(bits, depth, digits, rule)
            self.assertFalse(verdict.justified, (bits, depth, digits))
            self.assertIn("malformed", verdict.reason)
            self.assertIn(fragment, verdict.reason, verdict.reason)

    def test_rules_at_the_wrong_depth_are_refused(self):
        structure = build_length(64)
        leaf_digits = [9] + [0] * (structure.depth_max - 1)
        self.assertFalse(justify_prune(64, structure.depth_max - 1, leaf_digits,
                                       "two_adic").justified)
        self.assertFalse(justify_prune(64, 0, [9], "leaf").justified)
        level = PlanLevel(0, 2, 0, [(1, 0, 0)])
        self.assertFalse(justify_prune(64, 0, [9], "dual", plan_level=level).justified)
        self.assertFalse(justify_prune(64, 1, [9, 0], "dual").justified)


class FullWidthTests(unittest.TestCase):
    """Synthetic nodes at B = 468..512, built from the definitions."""

    def random_value(self, structure, generator):
        value = structure.forced_one_mask
        for orbit in structure.free_orbits:
            if generator.random() < 0.5:
                value |= orbit.mask
        return value

    def test_two_adic_and_leaf_at_full_width(self):
        outcomes = {True: 0, False: 0}
        for bits in range(468, 513):
            structure = build_length(bits)
            generator = random.Random(bits)
            for _ in range(12):
                value = self.random_value(structure, generator)
                depth = generator.randrange(0, structure.depth_max - 1)
                digits = [(value >> (4 * digit)) & 15 for digit in range(depth + 1)]
                verdict = justify_prune(bits, depth, digits, "two_adic")
                child = structure.node_value(digits, depth + 1)
                self.assertEqual(child % (1 << (4 * (depth + 1))),
                                 value % (1 << (4 * (depth + 1))))
                width = structure.width_after(depth)
                prefix = code_prefix(child, width)
                self.assertGreaterEqual(verdict.details["prefix"], prefix)
                if prefix and (int(str(child)[:prefix][::-1]) - child) % (
                        1 << min(prefix, 4 * (depth + 1))):
                    self.assertTrue(verdict.justified, (bits, depth))
                outcomes[verdict.justified] += 1
                leaf_digits = [(value >> (4 * digit)) & 15 for digit in range(structure.depth_max)]
                leaf = justify_prune(bits, structure.depth_max - 1, leaf_digits, "leaf")
                self.assertTrue(leaf.justified)
                self.assertEqual(leaf.details["value"], value)
                self.assertEqual(value.bit_length(), bits)
                broken = list(leaf_digits)
                broken[0] ^= 1
                self.assertIn("malformed", justify_prune(
                    bits, structure.depth_max - 1, broken, "leaf").reason)
        self.assertGreater(outcomes[True], 0)
        self.assertGreater(outcomes[False], 0)

    def test_dual_and_exact_rules_at_full_width(self):
        firing = {True: 0, False: 0}
        for bits in range(468, 513):
            structure = build_length(bits)
            generator = random.Random(1000 + bits)
            depth = structure.depth_max - 2
            masks = structure.masks_deeper_than(depth)
            for _ in range(6):
                value = self.random_value(structure, generator)
                digits = [(value >> (4 * digit)) & 15 for digit in range(depth + 1)]
                node = structure.node_value(digits, depth)
                prefix = leading_digit_prefix(node, structure.width_after(depth - 1))
                exponent = min(prefix, 109)
                self.assertGreaterEqual(exponent, 2)
                modulus = 5 ** exponent
                window = make_window(generator.randrange(1, modulus), masks, modulus)
                level = PlanLevel(depth, exponent, len(masks), [window])
                verdict = justify_prune(bits, depth, digits, "dual", plan_level=level,
                                        window_index=0)
                target = (int(str(node)[:exponent][::-1])
                          - structure.node_value(digits, depth + 1)) % modulus
                sums = {0}
                for mask in masks:
                    sums |= {total + mask for total in sums}
                reachable = any((total - target) % modulus == 0 for total in sums)
                fires = (window[0] * target + window[1]) % modulus > window[2]
                self.assertEqual(verdict.justified, fires)
                if fires:
                    self.assertFalse(reachable)
                firing[fires] += 1
                exact = justify_prune(bits, depth, digits, "five_adic_exact",
                                      modulus_exponent=exponent)
                self.assertEqual(exact.justified, not reachable)
                too_large = PlanLevel(depth, prefix + 1, len(masks), [window])
                self.assertFalse(justify_prune(bits, depth, digits, "dual",
                                               plan_level=too_large).justified)
        self.assertGreater(firing[True], 0)
        self.assertGreater(firing[False], 0)


def plan_text(bits, plan_levels):
    structure = build_length(bits)
    lines = ["bits %d" % bits, "hex_length %d" % structure.hex_length,
             "depth_max %d" % structure.depth_max, "reference_sha test", "flint_version test"]
    for depth in sorted(plan_levels):
        level = plan_levels[depth]
        lines += ["level %d" % depth, "modulus_exponent %d" % level.modulus_exponent,
                  "undecided %d" % level.undecided]
        lines += ["window %d %d %d" % window for window in level.windows]
    return "\n".join(lines + ["end"]) + "\n"


class PlanFileTests(unittest.TestCase):
    def test_parse_rejects_malformed_plans(self):
        good = plan_text(40, make_test_plan(40))
        self.assertEqual(prune_oracle.parse_plan(good).bits, 40)
        for broken in (good.replace("end\n", ""), good + "level 9\n",
                       good.replace("hex_length 10", "hex_length 11")):
            with self.assertRaises(ValueError):
                prune_oracle.parse_plan(broken)

    @unittest.skipUnless(any(PLAN_ROOT.glob(PLAN_PATTERN)), "no dumped plans under bin/dual_lattice")
    def test_dumped_plan_windows_are_valid(self):
        from experiments.dual_lattice.oracle_rules import window_status
        for path in sorted(PLAN_ROOT.glob(PLAN_PATTERN)):
            plan = prune_oracle.parse_plan(path.read_text(encoding="utf-8"))
            structure = build_length(plan.bits)
            for depth, level in plan.levels.items():
                masks = structure.masks_deeper_than(depth)
                self.assertEqual(level.undecided, len(masks), path.name)
                modulus = 5 ** level.modulus_exponent
                for window in level.windows:
                    valid, _, exact_span = window_status(*window, masks, modulus)
                    self.assertTrue(valid, (path.name, depth, window))
                    self.assertEqual(window[2], exact_span)

    @unittest.skipUnless((PLAN_ROOT / "parity_plans" / "1-30" / "100.plan").is_file(),
                         "no dumped parity plans for hex 1-30")
    def test_walk_with_dumped_plans_is_justified(self):
        rules = {}
        for bits in range(5, 101):
            path = PLAN_ROOT / "parity_plans" / "1-30" / ("%d.plan" % bits)
            plan = prune_oracle.parse_plan(path.read_text(encoding="utf-8"))
            walk = TreeWalk(bits, plan.levels, exact_rule=False).run()
            self.assertEqual(walk.covered, 2 ** len(walk.structure.free_orbits), bits)
            for entry in walk.prunes:
                verdict = oracle_verdict(entry, plan.levels,
                                         brute_force=entry["deeper_orbits"] <= BRUTE_FORCE_ORBITS)
                self.assertTrue(verdict.justified, (entry, verdict.details))
                rules[entry["rule"]] = rules.get(entry["rule"], 0) + 1
        self.assertGreater(rules.get("dual", 0), 1000, rules)


if __name__ == "__main__":
    unittest.main()
