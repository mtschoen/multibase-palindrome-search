"""Tests of the native dump converter and completeness accounting (no native code)."""

import io
import json
import pathlib
import tempfile
import unittest

from experiments.dual_lattice import prune_oracle
from experiments.dual_lattice.oracle_check import CheckOptions
from experiments.dual_lattice.oracle_native_nodes import convert_lines, record_of_node
from experiments.dual_lattice.oracle_rules import justify_prune
from experiments.dual_lattice.oracle_test_tree import TreeWalk, make_test_plan
from experiments.dual_lattice.test_prune_oracle import plan_text

OUTCOME_OF_RULE = {"dual": "dual", "two_adic": "two_adic", "leaf": "leaf_reject"}
DUMP_BITS = (31, 44, 48, 67)


def node_line(walk, entry, with_fields):
    value = walk.structure.node_value(entry["digits"], entry["depth"] + 1)
    line = "node B=%d d=%d lo=%x outcome=%s" % (
        walk.bits, entry["depth"] + 1, value, OUTCOME_OF_RULE[entry["rule"]])
    if with_fields and entry["rule"] == "dual":
        line += " window=%d K=%d prefix=%d" % (entry["window"], entry["modulus_exponent"],
                                               entry["prefix"])
    elif with_fields and entry["rule"] == "two_adic":
        line += " prefix=%d" % entry["prefix"]
    return line


def synthetic_dump(bits, with_fields=True, discarded_attempt=True):
    """Dump lines in the native format, trailers included, for the test walk of one length."""
    plan_levels = make_test_plan(bits)
    walk = TreeWalk(bits, plan_levels, exact_rule=False).run()
    lines = []
    if discarded_attempt and walk.prunes:
        lines += ["attempt B=%d cut=4" % bits, node_line(walk, walk.prunes[0], with_fields)]
    lines.append("attempt B=%d cut=12" % bits)
    node_lines = ["node B=%d d=%d lo=%x outcome=descend" % (bits, depth + 1, value)
                  for depth, value, _ in walk.descended]
    node_lines += [node_line(walk, entry, with_fields) for entry in walk.prunes]
    lines += node_lines
    lines.append("length B=%d nodes=0 prunes=0 leaves=0 hits= complete=1" % bits)
    per_depth = {}
    for line in node_lines:
        depth = int(line.split()[2].split("=")[1])
        per_depth[depth] = per_depth.get(depth, 0) + 1
    lines += ["sample B=%d d=%d emitted=%d" % (bits, depth, count)
              for depth, count in sorted(per_depth.items())]
    lines.append("sample-complete B=%d" % bits)
    return lines, walk, plan_levels


class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.folder = pathlib.Path(self.directory.name)
        self.lines = ["build source=0123abcd fault=0", "sample-config seed=7 rates=all"]
        self.walks = {}
        self.plan_levels = {}
        for bits in DUMP_BITS:
            lines, walk, plan_levels = synthetic_dump(bits)
            self.lines += lines
            self.walks[bits] = walk
            self.plan_levels[bits] = plan_levels
            (self.folder / ("%d.plan" % bits)).write_text(
                plan_text(bits, plan_levels), encoding="utf-8")

    def tearDown(self):
        self.directory.cleanup()

    def check_converted(self, lines, options=None):
        header, records = convert_lines(lines, source="synthetic")
        return self.check([header] + records, options)

    def check(self, records, options=None):
        plans = prune_oracle.PlanDirectory(self.folder)
        return prune_oracle.check_lines([json.dumps(record) for record in records], plans,
                                        options)

    def test_complete_dump_passes_with_every_field_checked(self):
        header, records = convert_lines(self.lines, source="synthetic")
        expected = sum(len(walk.prunes) for walk in self.walks.values())
        self.assertEqual(header["discarded_prunes"], len(DUMP_BITS))
        self.assertEqual(len(records), expected + len(DUMP_BITS))
        self.assertEqual(header["identity"]["build"]["source"], "0123abcd")
        self.assertEqual({record["rule"] for record in records}, {"dual", "two_adic", "leaf"})
        summary = self.check([header] + records)
        self.assertEqual(summary["outcome"], "pass", (summary["failures"],
                                                      summary["completeness_problems"]))
        self.assertEqual(summary["justified"], len(records))
        self.assertEqual(summary["discarded_records"], len(DUMP_BITS))
        self.assertEqual(summary["dual_without_window"], 0)
        self.assertEqual(sorted(summary["per_bits"], key=int), [str(bits) for bits in DUMP_BITS])
        self.assertEqual(summary["dump"]["complete"], list(DUMP_BITS))

    def test_dump_without_optional_fields_passes_and_counts_unnamed_windows(self):
        lines = []
        for bits in DUMP_BITS:
            lines += synthetic_dump(bits, with_fields=False, discarded_attempt=False)[0]
        summary = self.check_converted(lines)
        self.assertEqual(summary["outcome"], "pass", summary["completeness_problems"])
        self.assertGreater(summary["dual_without_window"], 0)

    def test_truncated_or_incomplete_dumps_fail(self):
        complete_lines = [index for index, line in enumerate(self.lines)
                          if line.startswith("sample-complete")]
        first_node = next(index for index, line in enumerate(self.lines)
                          if line.startswith("node") and index > 4)
        sample_line = next(index for index, line in enumerate(self.lines)
                           if line.startswith("sample B="))
        variants = {
            "cut before the last trailer": self.lines[:complete_lines[-1]],
            "cut at a node line boundary": self.lines[:first_node + 3],
            "a node line lost": self.lines[:first_node] + self.lines[first_node + 1:],
            "a sample line lost": self.lines[:sample_line] + self.lines[sample_line + 1:],
            "fault build": self.lines + ["fault_build fault=2 TEST ONLY"],
            "no node lines": [line for line in self.lines if not line.startswith("node")],
            "no trailers": [line for line in self.lines if not line.startswith("sample")],
        }
        for label, lines in variants.items():
            summary = self.check_converted(lines)
            self.assertEqual(summary["outcome"], "fail", label)
            self.assertTrue(summary["completeness_problems"], label)

    def test_records_removed_after_conversion_fail(self):
        header, records = convert_lines(self.lines)
        credited = [index for index, record in enumerate(records) if not record.get("discarded")]
        shortened = records[:credited[-1]] + records[credited[-1] + 1:]
        summary = self.check([header] + shortened)
        self.assertEqual(summary["outcome"], "fail")
        self.assertIn("differ from the header's prunes", summary["completeness_problems"][0])
        summary = self.check([header, header] + records)
        self.assertIn("2 native dump headers; expected one", summary["completeness_problems"])
        summary = self.check(records)
        self.assertIn("no native dump header", summary["completeness_problems"][0])

    def test_named_window_must_fire_and_be_the_first(self):
        bits, entry, firing = self.dual_entry_with_two_firing_windows()
        walk = self.walks[bits]
        header_lines = ["sample-complete B=%d" % bits]
        for window, outcome, problem_key in ((entry["window"], "pass", None),
                                             (firing[1], "fail", "named_window_not_first")):
            changed = dict(entry, window=window)
            summary = self.check_converted([node_line(walk, changed, True), "sample B=%d d=%d "
                                            "emitted=1" % (bits, entry["depth"] + 1)]
                                           + header_lines)
            self.assertEqual(summary["outcome"], outcome, summary["failures"])
            if problem_key:
                self.assertEqual(summary[problem_key], 1)
                self.assertEqual(summary["inconsistent_prefix"], 0)
                relaxed = self.check_converted(
                    [node_line(walk, changed, True),
                     "sample B=%d d=%d emitted=1" % (bits, entry["depth"] + 1)] + header_lines,
                    CheckOptions(allow_later_window=True))
                self.assertEqual(relaxed["outcome"], "pass")
        silent = [index for index in range(len(self.plan_levels[bits][entry["depth"]].windows))
                  if index not in firing]
        self.assertTrue(silent)
        changed = dict(entry, window=silent[0])
        summary = self.check_converted([node_line(walk, changed, True), "sample B=%d d=%d "
                                        "emitted=1" % (bits, entry["depth"] + 1)] + header_lines)
        self.assertEqual(summary["outcome"], "fail")
        self.assertEqual(summary["named_window_not_firing"], 1)
        self.assertEqual(summary["justified"], 1)
        self.assertEqual(summary["inconsistent_prefix"], 0)

    def dual_entry_with_two_firing_windows(self):
        for bits in range(40, 97):
            plan_levels = make_test_plan(bits)
            walk = TreeWalk(bits, plan_levels, exact_rule=False).run()
            for entry in walk.prunes:
                if entry["rule"] != "dual":
                    continue
                verdict = justify_prune(bits, entry["depth"], entry["digits"], "dual",
                                        plan_level=plan_levels[entry["depth"]],
                                        window_index=entry["window"])
                firing = verdict.details["firing_windows"]
                windows = len(plan_levels[entry["depth"]].windows)
                if len(firing) >= 2 and len(firing) < windows:
                    self.walks[bits] = walk
                    self.plan_levels[bits] = plan_levels
                    (self.folder / ("%d.plan" % bits)).write_text(
                        plan_text(bits, plan_levels), encoding="utf-8")
                    self.assertEqual(firing[0], entry["window"])
                    return bits, entry, firing
        self.fail("no dual prune with two firing windows and a silent one")

    def test_tampered_value_and_wrong_label_are_refused(self):
        _, records = convert_lines(self.lines)
        tampered = dict(records[0])
        tampered["lo"] = "%x" % (int(tampered["lo"], 16) ^ (1 << (tampered["bits"] - 2)))
        summary = self.check([tampered], CheckOptions(require_header=False))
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
        summary = self.check(relabelled, CheckOptions(require_header=False))
        self.assertEqual(summary["justified"], 0)
        self.assertEqual(summary["unjustified"], len(relabelled))

    def test_command_line_convert_then_check(self):
        dump = self.folder / "dump.txt"
        dump.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        nodes = self.folder / "nodes.jsonl"
        output = io.StringIO()
        self.assertEqual(prune_oracle.main(["convert", "--native", str(dump), "--output",
                                            str(nodes), "--source", "cpu"], output), 0)
        self.assertIn("records=", output.getvalue())
        audit = self.folder / "audit.jsonl"
        output = io.StringIO()
        status = prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir",
                                    str(self.folder), "--brute-force-below", "45",
                                    "--audit-file", str(audit)], output)
        self.assertEqual(status, 0, output.getvalue())
        record = json.loads(audit.read_text(encoding="utf-8"))
        self.assertGreater(record["counts"]["brute_forced"], 0)
        self.assertEqual(record["native_dump"]["identity"]["sample_config"]["seed"], "7")
        self.assertEqual(len(record["native_dump"]["dump_sha256"]), 64)
        self.assertIn("67", record["counts"]["per_bits"])

        dump.write_text("\n".join(self.lines[:-1]) + "\n", encoding="utf-8")
        output = io.StringIO()
        self.assertEqual(prune_oracle.main(["convert", "--native", str(dump), "--output",
                                            str(nodes)], output), 1)
        self.assertIn("INCOMPLETE B=67 has no sample-complete line", output.getvalue())
        output = io.StringIO()
        self.assertEqual(prune_oracle.main(["check", "--nodes", str(nodes), "--plan-dir",
                                            str(self.folder), "--audit-file", str(audit)],
                                           output), 1)

    def test_malformed_dump_lines_raise(self):
        with self.assertRaises(ValueError):
            convert_lines(["node B=40 d=2 outcome=dual"])
        with self.assertRaises(ValueError):
            convert_lines(["node B=40 d=2 lo=ff outcome=mystery"])
        with self.assertRaises(ValueError):
            convert_lines(["sample B=40 d=2 emitted=1", "sample B=40 d=2 emitted=1"])
        header, records = convert_lines(["HIT 9", "depth B=4 d=1 examined=1"])
        self.assertEqual(records, [])
        self.assertEqual(header["complete"], [])


if __name__ == "__main__":
    unittest.main()
