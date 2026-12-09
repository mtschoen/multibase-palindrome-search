"""Tests of the native dump converter on a synthetic dump (no native code)."""

import io
import json
import pathlib
import tempfile
import unittest

from experiments.dual_lattice import prune_oracle
from experiments.dual_lattice.oracle_native_nodes import convert_lines, record_of_node
from experiments.dual_lattice.oracle_test_tree import TreeWalk, make_test_plan
from experiments.dual_lattice.test_prune_oracle import plan_text

OUTCOME_OF_RULE = {"dual": "dual", "two_adic": "two_adic", "leaf": "leaf_reject"}
DUMP_BITS = (31, 44, 48, 67)


def synthetic_dump(bits):
    """Dump lines in the native format for the test walk of one bit length."""
    plan_levels = make_test_plan(bits)
    walk = TreeWalk(bits, plan_levels, exact_rule=False).run()
    lines = ["attempt B=%d cut=12" % bits]
    for depth, value, _ in walk.descended:
        lines.append("node B=%d d=%d lo=%x outcome=descend" % (bits, depth + 1, value))
    for entry in walk.prunes:
        value = walk.structure.node_value(entry["digits"], entry["depth"] + 1)
        lines.append("node B=%d d=%d lo=%x outcome=%s" % (
            bits, entry["depth"] + 1, value, OUTCOME_OF_RULE[entry["rule"]]))
    lines.append("length B=%d nodes=0 prunes=0 leaves=0 hits= complete=1" % bits)
    return lines, walk, plan_levels


class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.folder = pathlib.Path(self.directory.name)
        self.lines = []
        self.walks = {}
        for bits in DUMP_BITS:
            lines, walk, plan_levels = synthetic_dump(bits)
            self.lines += lines
            self.walks[bits] = walk
            (self.folder / ("%d.plan" % bits)).write_text(
                plan_text(bits, plan_levels), encoding="utf-8")

    def tearDown(self):
        self.directory.cleanup()

    def check(self, records):
        plans = prune_oracle.PlanDirectory(self.folder)
        return prune_oracle.check_lines([json.dumps(record) for record in records], plans)

    def test_converted_dump_is_justified_and_complete(self):
        records, counts = convert_lines(self.lines, source="synthetic")
        expected_prunes = sum(len(walk.prunes) for walk in self.walks.values())
        expected_descend = sum(len(walk.descended) for walk in self.walks.values())
        self.assertEqual(counts["prunes"], expected_prunes)
        self.assertEqual(counts["descend"], expected_descend)
        self.assertEqual({record["rule"] for record in records}, {"dual", "two_adic", "leaf"})
        summary = self.check(records)
        self.assertEqual(summary["outcome"], "pass", summary["failures"])
        self.assertEqual(summary["justified"], expected_prunes)
        dual = sum(1 for record in records if record["rule"] == "dual")
        self.assertEqual(summary["dual_without_window"], dual)

    def test_tampered_value_and_wrong_label_are_refused(self):
        records, _ = convert_lines(self.lines)
        tampered = dict(records[0])
        tampered["lo"] = "%x" % (int(tampered["lo"], 16) ^ (1 << (tampered["bits"] - 2)))
        summary = self.check([tampered])
        self.assertEqual(summary["unjustified"], 1)
        self.assertIn("reported value differs", summary["failures"][0])

        walk = self.walks[44]
        relabelled = []
        for depth, value, prefix in walk.descended:
            if depth < walk.structure.depth_max - 1 and prefix > 0:
                fields = {"B": "44", "d": str(depth + 1), "lo": "%x" % value,
                          "outcome": "two_adic"}
                relabelled.append(record_of_node(fields))
        self.assertTrue(relabelled)
        summary = self.check(relabelled)
        self.assertEqual(summary["justified"], 0)
        self.assertEqual(summary["unjustified"], len(relabelled))

    def test_command_line_convert_then_check(self):
        dump = self.folder / "dump.txt"
        dump.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        nodes = self.folder / "nodes.jsonl"
        output = io.StringIO()
        self.assertEqual(prune_oracle.main(["convert", "--native", str(dump), "--output",
                                            str(nodes), "--source", "cpu"], output), 0)
        self.assertIn("prunes=", output.getvalue())
        audit = self.folder / "audit.jsonl"
        output = io.StringIO()
        status = prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir",
                                    str(self.folder), "--brute-force-below", "45",
                                    "--audit-file", str(audit)], output)
        self.assertEqual(status, 0, output.getvalue())
        record = json.loads(audit.read_text(encoding="utf-8"))
        self.assertGreater(record["counts"]["brute_forced"], 0)

    def test_optional_window_and_prefix_fields_pass_through(self):
        walk = self.walks[48]
        lines = []
        for entry in walk.prunes:
            if entry["rule"] != "dual":
                continue
            value = walk.structure.node_value(entry["digits"], entry["depth"] + 1)
            lines.append("node B=48 d=%d lo=%x outcome=dual window=%d K=%d prefix=%d" % (
                entry["depth"] + 1, value, entry["window"], entry["modulus_exponent"],
                entry["prefix"]))
        records, _ = convert_lines(lines)
        self.assertTrue(records)
        summary = self.check(records)
        self.assertEqual(summary["outcome"], "pass", summary["failures"])
        self.assertEqual(summary["dual_without_window"], 0)
        self.assertEqual(summary["named_window_not_firing"], 0)
        wrong = dict(records[0], window=records[0]["window"] + 50, prefix=records[0]["prefix"] + 1)
        summary = self.check([wrong])
        self.assertEqual(summary["named_window_not_firing"], 1)
        self.assertEqual(summary["inconsistent_prefix"], 1)
        self.assertEqual(summary["outcome"], "fail")

    def test_malformed_dump_lines_raise(self):
        with self.assertRaises(ValueError):
            convert_lines(["node B=40 d=2 outcome=dual"])
        with self.assertRaises(ValueError):
            convert_lines(["node B=40 d=2 lo=ff outcome=mystery"])
        self.assertEqual(convert_lines(["HIT 9", "depth B=4 d=1 examined=1"])[0], [])


if __name__ == "__main__":
    unittest.main()
