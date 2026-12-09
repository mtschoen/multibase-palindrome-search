"""Independent prune oracle for the dual-lattice search.

Written from docs/VERIFICATION.md ("Soundness of the dual-lattice search
prunes", Oracle specification items 1 to 7) with Python integers only. It
deliberately shares no code with the search (src/dual/, src/tripal_dual_*),
the reference engine, or experiments/dual_lattice/orbits.py and
verify_plan.py: orbits come from oracle_orbits.py, predicates from
oracle_rules.py, plans from the parser below (format: plan_format.md).

Input: JSON lines, one pruned child per line (blank lines ignored):

    {"bits": 470, "depth": 12, "digits": "f0a3...", "rule": "two_adic"}
    {"bits": 470, "depth": 5, "digits": "f0a3c1", "rule": "dual",
     "modulus_exponent": 40, "window": 2}

- bits: bit length B, 1..512.
- depth: depth d of the pruned child (0 is a child of the root).
- digits: the hex digits h_0..h_d the child fixes, least significant first,
  one hex character per digit (exactly d + 1 characters); a JSON list of
  integers is also accepted. The high digits are their mirror.
- rule: "two_adic" (Rule 1), "dual" (Rule 2) or "leaf" (Rules 3 and 4: a
  leaf discarded by the mod 11 sieve or the palindrome check).
- modulus_exponent, window (dual only): K of the plan level used and the
  0-based index, in plan-file order, of the window that fired. A missing K
  is taken from the plan; a given K must equal it. A missing window index
  only skips the named-window report (counted as dual_without_window).
- lo (optional): the child's value as the search held it, in hex. Must equal
  lo(d + 1) rebuilt from the digits and the forced orbit.
- "five_adic_exact" is also accepted (exact reachability, with
  modulus_exponent); the search does not use it, the oracle's tests do.
- prefix (optional): the decimal prefix the binary used (for two_adic the
  child's, for dual the node's). Must be 0 or Lemma C's p.
- source (optional): free text, for example "cpu" or "gpu shard 1/3".

A dual prune is justified when some valid window of the level fires; whether
the named window is one of them is reported separately.

    python -B -m experiments.dual_lattice.prune_oracle check --nodes FILE \
        --plan-dir DIR [--brute-force-below BITS] [--audit-file PATH]

    python -B -m experiments.dual_lattice.prune_oracle convert --native DUMP \
        --output FILE [--source TEXT]

turns native --dump-nodes output into this format (oracle_native_nodes.py).
`check` prints counts per rule and depth, exits 1 on any unjustified prune or
inconsistent reported prefix, and appends an audit record to
bin/dual_lattice/oracle_audits.jsonl (or --audit-file).
"""

import argparse
import datetime
import hashlib
import json
import pathlib
import subprocess
import sys

from experiments.dual_lattice.oracle_native_nodes import convert_lines
from experiments.dual_lattice.oracle_rules import PlanLevel, Verdict, justify_prune

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_AUDIT_FILE = REPOSITORY_ROOT / "bin" / "dual_lattice" / "oracle_audits.jsonl"
REPORTED_FAILURE_LIMIT = 20


class Plan:
    def __init__(self, bits, hex_length, depth_max, levels, sha256):
        self.bits = bits
        self.hex_length = hex_length
        self.depth_max = depth_max
        self.levels = levels
        self.sha256 = sha256


def parse_plan(text):
    """Parse a plan (plan_format.md) into a Plan; raise ValueError if malformed."""
    header = {}
    levels = {}
    current = None
    ended = False
    for number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if ended:
            raise ValueError("line %d: content after end" % number)
        key, _, rest = line.partition(" ")
        fields = rest.split()
        if key == "end":
            ended = True
        elif key in ("bits", "hex_length", "depth_max"):
            header[key] = int(fields[0])
        elif key in ("reference_sha", "flint_version"):
            header[key] = rest
        elif key == "level":
            depth = int(fields[0])
            if levels and depth <= max(levels):
                raise ValueError("line %d: levels not ascending" % number)
            current = PlanLevel(depth, None, None, [])
            levels[depth] = current
        elif key == "modulus_exponent" and current is not None:
            current.modulus_exponent = int(fields[0])
        elif key == "undecided" and current is not None:
            current.undecided = int(fields[0])
        elif key == "window" and current is not None and len(fields) == 3:
            current.windows.append(tuple(int(field) for field in fields))
        else:
            raise ValueError("line %d: unexpected %r" % (number, line))
    if not ended:
        raise ValueError("plan has no end line")
    for key in ("bits", "hex_length", "depth_max"):
        if key not in header:
            raise ValueError("plan header lacks %s" % key)
    bits = header["bits"]
    hex_length = (bits + 3) // 4
    if header["hex_length"] != hex_length or header["depth_max"] != (hex_length + 1) // 2:
        raise ValueError("plan header inconsistent with bits %d" % bits)
    for level in levels.values():
        if level.modulus_exponent is None:
            raise ValueError("level %d lacks modulus_exponent" % level.level)
    sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return Plan(bits, hex_length, header["depth_max"], levels, sha256)


class PlanDirectory:
    """Loads `<B>.plan` from a directory once per bit length."""

    def __init__(self, directory):
        self.directory = pathlib.Path(directory) if directory else None
        self.plans = {}

    def plan_for(self, bits):
        if bits not in self.plans:
            plan = None
            if self.directory is not None:
                path = self.directory / ("%d.plan" % bits)
                if path.is_file():
                    plan = parse_plan(path.read_text(encoding="utf-8"))
                    if plan.bits != bits:
                        raise ValueError("%s holds bits %d" % (path, plan.bits))
            self.plans[bits] = plan
        return self.plans[bits]

    def hashes(self):
        return {str(bits): plan.sha256 for bits, plan in sorted(self.plans.items()) if plan}


def check_record(record, plans, brute_force_below):
    """Justify one parsed node record; return a Verdict."""
    bits, depth, rule = record["bits"], record["depth"], record["rule"]
    if isinstance(bits, int) and 1 <= bits <= 512:
        plans.plan_for(bits)
    plan_level = None
    window = None
    if rule == "dual":
        plan = plans.plan_for(bits)
        if plan is None or depth not in plan.levels:
            return _refusal(rule, "no plan level for B=%r at depth %r" % (bits, depth))
        plan_level = plan.levels[depth]
        exponent = record.get("modulus_exponent", plan_level.modulus_exponent)
        if exponent != plan_level.modulus_exponent:
            return _refusal(rule, "reported K %r differs from the plan's %d" % (
                exponent, plan_level.modulus_exponent))
        window = record.get("window")
        if window is not None and not isinstance(window, int):
            return _refusal(rule, "window index %r is not an integer" % (window,))
    value = record.get("lo")
    if value is not None:
        value = int(value, 16)
    return justify_prune(bits, depth, record["digits"], rule, plan_level=plan_level,
                         window_index=window, reported_prefix=record.get("prefix"),
                         reported_value=value,
                         modulus_exponent=record.get("modulus_exponent"),
                         brute_force=brute_force_below is not None and bits < brute_force_below)


def _refusal(rule, reason):
    return Verdict(False, rule, "malformed: " + reason)


def _parse_line(line):
    record = json.loads(line)
    if not isinstance(record, dict):
        raise ValueError("record is not an object")
    for key in ("bits", "depth", "digits", "rule"):
        if key not in record:
            raise ValueError("record lacks %s" % key)
    return record


def check_lines(lines, plans, brute_force_below=None):
    """Check every node line; return a summary dict (counts are plain ints)."""
    per_rule_depth = {}
    summary = {"justified": 0, "unjustified": 0, "named_window_not_firing": 0,
               "dual_without_window": 0,
               "inconsistent_prefix": 0, "brute_forced": 0, "brute_force_values": 0,
               "failures": []}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = _parse_line(line)
            verdict = check_record(record, plans, brute_force_below)
            rule, depth = record["rule"], record["depth"]
        except (ValueError, TypeError, KeyError) as error:
            rule, depth = "unreadable", None
            verdict = _refusal("unreadable", str(error))
        bucket = per_rule_depth.setdefault(str(rule), {}).setdefault(
            str(depth), {"justified": 0, "unjustified": 0})
        outcome = "justified" if verdict.justified else "unjustified"
        bucket[outcome] += 1
        summary[outcome] += 1
        details = verdict.details
        if details.get("named_window_fires") is False:
            summary["named_window_not_firing"] += 1
        if rule == "dual" and "firing_windows" in details and "named_window" not in details:
            summary["dual_without_window"] += 1
        if details.get("reported_prefix_consistent") is False:
            summary["inconsistent_prefix"] += 1
            if verdict.justified:
                _remember(summary, number, "reported prefix %r is neither 0 nor Lemma C's %r" % (
                    details.get("reported_prefix"), details.get("lemma_c_prefix")))
        report = details.get("brute_force")
        if report and report.get("enumerated"):
            summary["brute_forced"] += 1
            summary["brute_force_values"] += report["enumerated"]
        if not verdict.justified:
            _remember(summary, number, "%s: %s" % (rule, verdict.reason))
    summary["per_rule_depth"] = per_rule_depth
    summary["outcome"] = "pass" if summary["unjustified"] == 0 and \
        summary["inconsistent_prefix"] == 0 else "fail"
    return summary


def _remember(summary, number, text):
    if len(summary["failures"]) < REPORTED_FAILURE_LIMIT:
        summary["failures"].append("line %d: %s" % (number, text))


def _git_state():
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPOSITORY_ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=REPOSITORY_ROOT,
                                capture_output=True, text=True, check=True).stdout
        return commit, bool(status.strip())
    except (OSError, subprocess.CalledProcessError):
        return None, None


def audit_record(nodes_bytes, plans, summary, brute_force_below):
    commit, dirty = _git_state()
    return {
        "tool": "prune_oracle",
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "nodes_sha256": hashlib.sha256(nodes_bytes).hexdigest(),
        "plan_sha256": plans.hashes(),
        "brute_force_below": brute_force_below,
        "counts": {key: summary[key] for key in (
            "justified", "unjustified", "named_window_not_firing", "dual_without_window",
            "inconsistent_prefix",
            "brute_forced", "brute_force_values", "per_rule_depth")},
        "outcome": summary["outcome"],
        "git_commit": commit,
        "git_dirty": dirty,
    }


def print_summary(summary, stream):
    stream.write("rule depth justified unjustified\n")
    for rule in sorted(summary["per_rule_depth"]):
        depths = summary["per_rule_depth"][rule]
        for depth in sorted(depths, key=lambda text: (len(text), text)):
            bucket = depths[depth]
            stream.write("%s %s %d %d\n" % (rule, depth, bucket["justified"],
                                             bucket["unjustified"]))
    stream.write("total justified=%d unjustified=%d named_window_not_firing=%d "
                 "dual_without_window=%d inconsistent_prefix=%d brute_forced=%d "
                 "brute_force_values=%d outcome=%s\n" % (
                     summary["justified"], summary["unjustified"],
                     summary["named_window_not_firing"], summary["dual_without_window"],
                     summary["inconsistent_prefix"],
                     summary["brute_forced"], summary["brute_force_values"],
                     summary["outcome"]))
    for failure in summary["failures"]:
        stream.write("FAIL %s\n" % failure)


def convert_dump(options, stream):
    text = pathlib.Path(options.native).read_text(encoding="utf-8")
    records, counts = convert_lines(text.splitlines(), options.source)
    with open(options.output, "w", encoding="utf-8", newline="\n") as output:
        for record in records:
            output.write(json.dumps(record) + "\n")
    stream.write("node_lines=%d prunes=%d descend=%d accept=%d\n" % (
        counts["node_lines"], counts["prunes"], counts["descend"], counts["accept"]))
    return 0


def main(arguments=None, stream=None):
    stream = stream if stream is not None else sys.stdout
    parser = argparse.ArgumentParser(prog="prune_oracle", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="justify every pruned node of a JSONL file")
    check.add_argument("--nodes", required=True)
    check.add_argument("--plan-dir", default=None)
    check.add_argument("--brute-force-below", type=int, default=None, metavar="BITS")
    check.add_argument("--audit-file", default=str(DEFAULT_AUDIT_FILE))
    convert = commands.add_parser("convert", help="turn native --dump-nodes output into records")
    convert.add_argument("--native", required=True, help="file holding the native dump")
    convert.add_argument("--output", required=True, help="JSONL file to write")
    convert.add_argument("--source", default=None, help="text for each record's source field")
    options = parser.parse_args(arguments)
    if options.command == "convert":
        return convert_dump(options, stream)
    nodes_bytes = pathlib.Path(options.nodes).read_bytes()
    plans = PlanDirectory(options.plan_dir)
    summary = check_lines(nodes_bytes.decode("utf-8").splitlines(), plans,
                          options.brute_force_below)
    print_summary(summary, stream)
    audit_path = pathlib.Path(options.audit_file)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as audit:
        audit.write(json.dumps(audit_record(nodes_bytes, plans, summary,
                                            options.brute_force_below)) + "\n")
    return 0 if summary["outcome"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
