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
- discarded (optional): true for a record of a discarded CPU attempt; it is
  checked but left out of the completeness accounting.
- lo (optional): the child's value as the search held it, in hex. Must equal
  lo(d + 1) rebuilt from the digits and the forced orbit.
- Any other rule (including the oracle-internal "five_adic_exact") is refused.
- prefix (optional): the decimal prefix the binary used (for two_adic the
  child's, for dual the node's). Must equal Lemma C's p, be at most the
  oracle's P, and be at least 1 (two_adic) or K (dual).
- source (optional): free text, for example "cpu" or "gpu shard 1/3".

A header record {"kind": "native_dump", ...} (written by `convert`, see
oracle_native_nodes.py) carries the dump's completeness counts; `check`
requires exactly one unless --no-dump-header.

A dual prune is justified when some valid window of the level fires. A named
window that does not fire fails the run; one that fires but is not the first
firing window in plan order fails it unless --allow-later-window.

    python -B -m experiments.dual_lattice.prune_oracle check --nodes FILE \
        --plan-dir DIR [--brute-force-below BITS] [--audit-file PATH]

    python -B -m experiments.dual_lattice.prune_oracle convert --native DUMP \
        --output FILE [--source TEXT]

turns native --dump-nodes output into this format (oracle_native_nodes.py).
`check` prints counts per rule and depth and exits 1 on any unjustified prune,
inconsistent reported prefix, named-window mismatch, completeness problem
(missing or duplicated header, sample counts differing from the node lines or
records, a bit length without sample-complete, a fault-injection build) or
when no record was checked (unless --allow-empty). It appends an audit record
to bin/dual_lattice/oracle_audits.jsonl (or --audit-file).
"""

import argparse
import datetime
import hashlib
import json
import pathlib
import subprocess
import sys

from experiments.dual_lattice.oracle_check import (
    COUNT_KEYS, CheckOptions, check_lines, check_record, print_summary)
from experiments.dual_lattice.oracle_native_nodes import convert_lines, dump_problems
from experiments.dual_lattice.oracle_rules import PlanLevel

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_AUDIT_FILE = REPOSITORY_ROOT / "bin" / "dual_lattice" / "oracle_audits.jsonl"
__all__ = ["CheckOptions", "Plan", "PlanDirectory", "check_lines", "check_record", "main",
           "parse_plan"]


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


def _git_state():
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPOSITORY_ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=REPOSITORY_ROOT,
                                capture_output=True, text=True, check=True).stdout
        return commit, bool(status.strip())
    except (OSError, subprocess.CalledProcessError):
        return None, None


def audit_record(nodes_bytes, plans, summary, options):
    commit, dirty = _git_state()
    counts = {key: summary[key] for key in COUNT_KEYS}
    counts["per_rule_depth"] = summary["per_rule_depth"]
    counts["per_bits"] = summary["per_bits"]
    return {
        "tool": "prune_oracle",
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "nodes_sha256": hashlib.sha256(nodes_bytes).hexdigest(),
        "plan_sha256": plans.hashes(),
        "native_dump": summary["dump"],
        "options": {"brute_force_below": options.brute_force_below,
                    "require_header": options.require_header,
                    "allow_empty": options.allow_empty,
                    "allow_later_window": options.allow_later_window},
        "counts": counts,
        "completeness_problems": summary["completeness_problems"],
        "outcome": summary["outcome"],
        "git_commit": commit,
        "git_dirty": dirty,
    }


def convert_dump(options, stream):
    """Write the header and the records; exit 1 if the dump is already incomplete."""
    text = pathlib.Path(options.native).read_text(encoding="utf-8")
    header, records = convert_lines(text.splitlines(), options.source)
    with open(options.output, "w", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(header) + "\n")
        for record in records:
            output.write(json.dumps(record) + "\n")
    credited = {}
    for record in records:
        if not record.get("discarded"):
            key = (record["bits"], record["depth"] + 1)
            credited[key] = credited.get(key, 0) + 1
    problems = dump_problems(header, credited)
    stream.write("records=%d discarded=%d complete=%s\n" % (
        len(records), header["discarded_prunes"], ",".join(map(str, header["complete"]))))
    for problem in problems:
        stream.write("INCOMPLETE %s\n" % problem)
    return 1 if problems else 0


def main(arguments=None, stream=None):
    stream = stream if stream is not None else sys.stdout
    parser = argparse.ArgumentParser(prog="prune_oracle", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="justify every pruned node of a JSONL file")
    check.add_argument("--nodes", required=True)
    check.add_argument("--plan-dir", default=None)
    check.add_argument("--brute-force-below", type=int, default=None, metavar="BITS")
    check.add_argument("--audit-file", default=str(DEFAULT_AUDIT_FILE))
    check.add_argument("--no-dump-header", action="store_true",
                       help="accept hand-made input without a native dump header")
    check.add_argument("--allow-empty", action="store_true",
                       help="pass even when no record was checked")
    check.add_argument("--allow-later-window", action="store_true",
                       help="pass when a named window fires but is not the first firing one")
    convert = commands.add_parser("convert", help="turn native --dump-nodes output into records")
    convert.add_argument("--native", required=True, help="file holding the native dump")
    convert.add_argument("--output", required=True, help="JSONL file to write")
    convert.add_argument("--source", default=None, help="text for each record's source field")
    options = parser.parse_args(arguments)
    if options.command == "convert":
        return convert_dump(options, stream)
    nodes_bytes = pathlib.Path(options.nodes).read_bytes()
    plans = PlanDirectory(options.plan_dir)
    check_options = CheckOptions(options.brute_force_below, not options.no_dump_header,
                                 options.allow_empty, options.allow_later_window)
    summary = check_lines(nodes_bytes.decode("utf-8").splitlines(), plans, check_options)
    print_summary(summary, stream)
    audit_path = pathlib.Path(options.audit_file)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as audit:
        audit.write(json.dumps(audit_record(nodes_bytes, plans, summary, check_options)) + "\n")
    return 0 if summary["outcome"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
