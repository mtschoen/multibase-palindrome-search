"""Convert the native --dump-nodes output into prune oracle records.

The native drivers (tripal_dual_cpu, tripal_dual_cuda with --dump-nodes)
print, per examined child,

    node B=<b> d=<d> lo=<hex> outcome=<descend|dual|two_adic|leaf_reject|accept>

where d = (level the child sets) + 1, so the oracle's depth is d - 1, and lo
is the child's value. Pruning outcomes become one oracle record each (see
prune_oracle.py for the format); descend and accept lines are not prunes.
Optional fields window=<i> (first firing window, plan-file order), K=<k>
and prefix=<p> (the decimal prefix the search used) pass through.

Completeness lines (the native emitter prints them after a complete run):

    sample B=<b> d=<d> emitted=<n>    node lines emitted for (B, d), credited work only
    sample-complete B=<b>             the bit length finished and every sample line is out
    sample-config seed=<s> rates=<..> optional, the sampling parameters
    build source=<identity> fault=<n> optional, the binary's source identity
    fault_build ...                   a TEST ONLY fault-injection binary: always a failure
    attempt B=<b> cut=<c>             CPU: node lines of B before the last attempt
                                      line belong to a discarded attempt

The converter writes one header record first, {"kind": "native_dump", ...},
holding the dump's SHA-256, the identity, the expected counts, the credited
node and prune counts it saw, and the completed bit lengths; `dump_problems`
compares a header with the records. Records of discarded attempts are kept
(they are real decisions) with "discarded": true and are left out of the
accounting.

This reads only the dump's text format; it shares no code with the search.
"""

import hashlib

HEADER_KIND = "native_dump"
RULE_OF_OUTCOME = {"dual": "dual", "two_adic": "two_adic", "leaf_reject": "leaf"}
NOT_PRUNES = ("descend", "accept")
OPTIONAL_FIELDS = (("window", "window"), ("K", "modulus_exponent"), ("prefix", "prefix"))


def parse_fields(parts, line):
    fields = {}
    for part in parts:
        key, separator, value = part.partition("=")
        if not separator:
            raise ValueError("field without '=': %r in %r" % (part, line))
        fields[key] = value
    return fields


def parse_node_line(line):
    """Return the key=value fields of a `node` line, or None for any other line."""
    parts = line.split()
    if not parts or parts[0] != "node":
        return None
    fields = parse_fields(parts[1:], line)
    for key in ("B", "d", "lo", "outcome"):
        if key not in fields:
            raise ValueError("node line lacks %s: %r" % (key, line))
    return fields


def record_of_node(fields, source=None):
    """Oracle record for one pruning node line, or None for descend and accept."""
    outcome = fields["outcome"]
    if outcome in NOT_PRUNES:
        return None
    if outcome not in RULE_OF_OUTCOME:
        raise ValueError("unknown outcome %r" % outcome)
    bits = int(fields["B"])
    node_depth = int(fields["d"])
    if node_depth < 1:
        raise ValueError("node depth %d below 1" % node_depth)
    value = int(fields["lo"], 16)
    digits = "".join("%x" % ((value >> (4 * digit)) & 15) for digit in range(node_depth))
    record = {"bits": bits, "depth": node_depth - 1, "digits": digits,
              "rule": RULE_OF_OUTCOME[outcome], "lo": "%x" % value}
    for native_key, record_key in OPTIONAL_FIELDS:
        if native_key in fields:
            record[record_key] = int(fields[native_key])
    if source is not None:
        record["source"] = source
    return record


class _LengthState:
    def __init__(self):
        self.node_lines = {}
        self.prunes = {}
        self.records = []
        self.discarded = []


def _increment(table, key):
    table[key] = table.get(key, 0) + 1


def _field(parts, line, key):
    return int(parse_fields(parts[1:], line)[key])


def convert_lines(lines, source=None):
    """Return (header, records) for an iterable of dump lines."""
    lines = list(lines)
    states = {}
    expected = {}
    complete = set()
    identity = {}
    fault_build = False
    for line in lines:
        parts = line.split()
        if not parts:
            continue
        kind = parts[0]
        if kind == "node":
            fields = parse_node_line(line)
            node_depth = int(fields["d"])
            state = states.setdefault(int(fields["B"]), _LengthState())
            _increment(state.node_lines, node_depth)
            record = record_of_node(fields, source)
            if record is not None:
                _increment(state.prunes, node_depth)
                state.records.append(record)
        elif kind == "attempt":
            state = states.setdefault(_field(parts, line, "B"), _LengthState())
            for record in state.records:
                record["discarded"] = True
            state.discarded += state.records
            state.records, state.node_lines, state.prunes = [], {}, {}
        elif kind == "sample":
            fields = parse_fields(parts[1:], line)
            per_depth = expected.setdefault(int(fields["B"]), {})
            node_depth = int(fields["d"])
            if node_depth in per_depth:
                raise ValueError("duplicate sample line: %r" % line)
            per_depth[node_depth] = int(fields["emitted"])
        elif kind == "sample-complete":
            complete.add(_field(parts, line, "B"))
        elif kind == "sample-config":
            identity["sample_config"] = parse_fields(parts[1:], line)
        elif kind == "build":
            identity["build"] = parse_fields(parts[1:], line)
            fault_build = fault_build or identity["build"].get("fault", "0") != "0"
        elif kind == "fault_build":
            fault_build = True
    header = {
        "kind": HEADER_KIND,
        "dump_sha256": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest(),
        "source": source, "identity": identity, "fault_build": fault_build,
        "expected_emitted": _keyed(expected),
        "credited_node_lines": _keyed({bits: state.node_lines for bits, state in states.items()}),
        "credited_prunes": _keyed({bits: state.prunes for bits, state in states.items()}),
        "discarded_prunes": sum(len(state.discarded) for state in states.values()),
        "complete": sorted(complete),
    }
    records = []
    for bits in sorted(states):
        records += states[bits].discarded + states[bits].records
    return header, records


def _keyed(nested):
    """JSON-ready {B: {d: n}} with string keys; zero counts and empty lengths dropped."""
    result = {}
    for bits, per_depth in sorted(nested.items(), key=lambda item: int(item[0])):
        kept = {str(depth): count for depth, count in
                sorted(per_depth.items(), key=lambda item: int(item[0])) if count}
        if kept:
            result[str(bits)] = kept
    return result


def dump_problems(header, credited_record_counts):
    """Compare a native header with the credited records present.

    `credited_record_counts` maps (bits, native depth d) to the number of
    non-discarded records in the checked file. Returns a list of problems.
    """
    problems = []
    if header.get("fault_build"):
        problems.append("dump comes from a fault-injection build")
    expected = _keyed(header.get("expected_emitted", {}))
    seen = _keyed(header.get("credited_node_lines", {}))
    complete = {str(bits) for bits in header.get("complete", [])}
    for bits in sorted(set(expected) | set(seen), key=int):
        if bits not in complete:
            problems.append("B=%s has no sample-complete line" % bits)
        if expected.get(bits, {}) != seen.get(bits, {}):
            problems.append("B=%s node lines per depth %s differ from sample lines %s" % (
                bits, seen.get(bits, {}), expected.get(bits, {})))
    present = {}
    for (bits, node_depth), count in credited_record_counts.items():
        present.setdefault(bits, {})[node_depth] = count
    present = _keyed(present)
    prunes = _keyed(header.get("credited_prunes", {}))
    for bits in sorted(set(present) | set(prunes), key=int):
        if present.get(bits, {}) != prunes.get(bits, {}):
            problems.append("B=%s records per depth %s differ from the header's prunes %s" % (
                bits, present.get(bits, {}), prunes.get(bits, {})))
    return problems
