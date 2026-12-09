"""Convert the native --dump-nodes output into prune oracle records.

The native drivers (tripal_dual_cpu, tripal_dual_cuda with --dump-nodes)
print, per examined child,

    node B=<b> d=<d> lo=<hex> outcome=<descend|dual|two_adic|leaf_reject|accept>

where d = (level the child sets) + 1, so the oracle's depth is d - 1, and lo
is the child's value. Pruning outcomes become one oracle record each (see
prune_oracle.py for the format); descend and accept lines are not prunes.
Optional fields window=<i> (first firing window, plan-file order), K=<k>
and prefix=<p> (the decimal prefix the search used) pass through to the
record when present. Without them the oracle takes K from the plan and skips
the named-window and prefix reports.
Every other line (attempt, audit, depth, length, HIT) is ignored.

This reads only the dump's text format; it shares no code with the search.
"""

RULE_OF_OUTCOME = {"dual": "dual", "two_adic": "two_adic", "leaf_reject": "leaf"}
NOT_PRUNES = ("descend", "accept")
OPTIONAL_FIELDS = (("window", "window"), ("K", "modulus_exponent"), ("prefix", "prefix"))


def parse_node_line(line):
    """Return the key=value fields of a `node` line, or None for any other line."""
    parts = line.split()
    if not parts or parts[0] != "node":
        return None
    fields = {}
    for part in parts[1:]:
        key, separator, value = part.partition("=")
        if not separator:
            raise ValueError("node line field without '=': %r" % part)
        fields[key] = value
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


def convert_lines(lines, source=None):
    """Return (records, counts) for an iterable of dump lines."""
    records = []
    counts = {"node_lines": 0, "prunes": 0, "descend": 0, "accept": 0}
    for line in lines:
        fields = parse_node_line(line)
        if fields is None:
            continue
        counts["node_lines"] += 1
        record = record_of_node(fields, source)
        if record is None:
            counts[fields["outcome"]] += 1
        else:
            counts["prunes"] += 1
            records.append(record)
    return records, counts
