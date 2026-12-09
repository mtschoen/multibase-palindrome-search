"""The `check` pass of the prune oracle: justify every record, account for completeness.

See prune_oracle.py for the input format. Deliberately shares no code with
the search (src/dual/, the native drivers), orbits.py or verify_plan.py.
"""

import json

from experiments.dual_lattice.oracle_native_nodes import HEADER_KIND, dump_problems
from experiments.dual_lattice.oracle_rules import SEARCH_RULES, Verdict, justify_prune

REPORTED_FAILURE_LIMIT = 20
COUNT_KEYS = ("justified", "unjustified", "named_window_not_firing", "named_window_not_first",
              "dual_without_window", "inconsistent_prefix", "brute_forced",
              "brute_force_values", "brute_force_skipped", "discarded_records")


class CheckOptions:
    """Switches of one check run.

    require_header: the input must carry one native dump header whose counts
    match the records (off only for hand-made input). allow_empty: zero
    checked records may pass. allow_later_window: a named window that fires
    but is not the first firing window in plan order may pass.
    """

    def __init__(self, brute_force_below=None, require_header=True, allow_empty=False,
                 allow_later_window=False):
        self.brute_force_below = brute_force_below
        self.require_header = require_header
        self.allow_empty = allow_empty
        self.allow_later_window = allow_later_window


def refusal(rule, reason):
    return Verdict(False, rule, "malformed: " + reason)


def check_record(record, plans, brute_force_below):
    """Justify one parsed node record; return a Verdict."""
    bits, depth, rule = record["bits"], record["depth"], record["rule"]
    if isinstance(bits, int) and 1 <= bits <= 512:
        plans.plan_for(bits)
    if rule not in SEARCH_RULES:
        return refusal(str(rule), "rule %r is not a rule of the search" % (rule,))
    plan_level = None
    window = None
    if rule == "dual":
        plan = plans.plan_for(bits)
        if plan is None or depth not in plan.levels:
            return refusal(rule, "no plan level for B=%r at depth %r" % (bits, depth))
        plan_level = plan.levels[depth]
        exponent = record.get("modulus_exponent", plan_level.modulus_exponent)
        if exponent != plan_level.modulus_exponent:
            return refusal(rule, "reported K %r differs from the plan's %d" % (
                exponent, plan_level.modulus_exponent))
        window = record.get("window")
        if window is not None and not isinstance(window, int):
            return refusal(rule, "window index %r is not an integer" % (window,))
    value = record.get("lo")
    if value is not None:
        value = int(value, 16)
    return justify_prune(bits, depth, record["digits"], rule, plan_level=plan_level,
                         window_index=window, reported_prefix=record.get("prefix"),
                         reported_value=value,
                         brute_force=brute_force_below is not None and bits < brute_force_below)


def _parse_line(line):
    record = json.loads(line)
    if not isinstance(record, dict):
        raise ValueError("record is not an object")
    if record.get("kind") == HEADER_KIND:
        return record
    for key in ("bits", "depth", "digits", "rule"):
        if key not in record:
            raise ValueError("record lacks %s" % key)
    return record


def check_lines(lines, plans, options=None):
    """Check every line; return a summary dict (counts are plain ints)."""
    options = options if options is not None else CheckOptions()
    summary = {key: 0 for key in COUNT_KEYS}
    summary.update({"failures": [], "per_rule_depth": {}, "per_bits": {},
                    "completeness_problems": [], "dump": None})
    headers = []
    credited_counts = {}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = _parse_line(line)
            if record.get("kind") == HEADER_KIND:
                headers.append(record)
                continue
            verdict = check_record(record, plans, options.brute_force_below)
            rule, depth, bits = record["rule"], record["depth"], record["bits"]
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            rule, depth, bits, record = "unreadable", None, None, {}
            verdict = refusal("unreadable", str(error))
        _tally(summary, number, record, verdict, rule, depth, bits, options)
        if record and not record.get("discarded") and isinstance(depth, int):
            key = (bits, depth + 1)
            credited_counts[key] = credited_counts.get(key, 0) + 1
    problems = summary["completeness_problems"]
    if len(headers) > 1:
        problems.append("%d native dump headers; expected one" % len(headers))
    if headers:
        header = headers[0]
        summary["dump"] = {key: header.get(key) for key in (
            "dump_sha256", "source", "identity", "complete", "discarded_prunes")}
        problems += dump_problems(header, credited_counts)
    elif options.require_header:
        problems.append("no native dump header (convert output); --no-dump-header for "
                        "hand-made input")
    checked = summary["justified"] + summary["unjustified"]
    if checked == 0 and not options.allow_empty:
        problems.append("no records were checked")
    failed = (summary["unjustified"] or summary["inconsistent_prefix"]
              or summary["named_window_not_firing"] or problems
              or (summary["named_window_not_first"] and not options.allow_later_window))
    summary["outcome"] = "fail" if failed else "pass"
    return summary


def _tally(summary, number, record, verdict, rule, depth, bits, options):
    bucket = summary["per_rule_depth"].setdefault(str(rule), {}).setdefault(
        str(depth), {"justified": 0, "unjustified": 0})
    outcome = "justified" if verdict.justified else "unjustified"
    bucket[outcome] += 1
    summary[outcome] += 1
    summary["per_bits"].setdefault(str(bits), {"justified": 0, "unjustified": 0})[outcome] += 1
    if record.get("discarded"):
        summary["discarded_records"] += 1
    details = verdict.details
    if details.get("named_window_fires") is False:
        summary["named_window_not_firing"] += 1
        _remember(summary, number, "named window %r does not fire (firing: %r)" % (
            details.get("named_window"), details.get("firing_windows")))
    elif details.get("named_window_first") is False:
        summary["named_window_not_first"] += 1
        if not options.allow_later_window:
            _remember(summary, number, "named window %r is not the first firing window %r" % (
                details.get("named_window"), details.get("firing_windows")))
    if rule == "dual" and "firing_windows" in details and "named_window" not in details:
        summary["dual_without_window"] += 1
    if details.get("reported_prefix_consistent") is False:
        summary["inconsistent_prefix"] += 1
        _remember(summary, number, "reported prefix %r inconsistent (Lemma C %r, P %r)" % (
            details.get("reported_prefix"), details.get("lemma_c_prefix"),
            details.get("prefix")))
    report = details.get("brute_force")
    if report:
        if report.get("enumerated"):
            summary["brute_forced"] += 1
            summary["brute_force_values"] += report["enumerated"]
        if report.get("skipped"):
            summary["brute_force_skipped"] += 1
    if not verdict.justified:
        _remember(summary, number, "%s: %s" % (rule, verdict.reason))


def _remember(summary, number, text):
    if len(summary["failures"]) < REPORTED_FAILURE_LIMIT:
        summary["failures"].append("line %d: %s" % (number, text))


def print_summary(summary, stream):
    stream.write("rule depth justified unjustified\n")
    for rule in sorted(summary["per_rule_depth"]):
        depths = summary["per_rule_depth"][rule]
        for depth in sorted(depths, key=lambda text: (len(text), text)):
            bucket = depths[depth]
            stream.write("%s %s %d %d\n" % (rule, depth, bucket["justified"],
                                             bucket["unjustified"]))
    stream.write("total " + " ".join("%s=%d" % (key, summary[key]) for key in COUNT_KEYS)
                 + " outcome=%s\n" % summary["outcome"])
    for problem in summary["completeness_problems"]:
        stream.write("INCOMPLETE %s\n" % problem)
    for failure in summary["failures"]:
        stream.write("FAIL %s\n" % failure)
