"""Tie the enumeration and oracle sample audits of a hex length to its completion records (read-only).

The audited search is MuditAtrey's certified search for numbers palindromic in bases 2, 10 and 16
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT) as ported to src/dual. This module adds no search logic: it
only compares records that other modules wrote.

The audits prove properties of the audit build's runs. They support a completion record only when, for its hex
length, all of the following hold, and this module checks each one:
  - an `enumeration_audit` and an `oracle_sample_audit` record (not negative controls) each have outcome `pass`,
    no failures, and were built from the same audit source identity (fault 0, source equal to the working tree's);
  - the oracle record's runs all passed and completed all four bit lengths;
  - both audits verified the plans whose hashes back the completion records (in-run `verified_plan_sha256`, or the
    plan_audits.jsonl sidecar for records from before in-run verification, as `completion_merge.plan_backing`);
  - the enumeration audit's `production_gpu` binary hash equals the records' `binary_sha256` and the hash of the
    preserved binary of record;
  - the `production_gpu` configuration's raw length lines equal the merged records' nodes, prunes, leaves, hits and
    cut at every bit length, with complete=1.
No other audit record of that hex length (negative controls aside) may have an outcome other than `pass`.

Usage:
  python -B -m experiments.dual_lattice.audit_tieout --hex-from 118 --hex-to 128 [--completions PATH]
      [--plan-audits PATH] [--audits PATH] [--binary PATH]

Prints one line per hex length with the sampled prunes the oracle checked and the sample exponent per depth range
(a node at depth d is sampled with probability 2^-s), then a summary. Exit 0 only when every hex length ties out.
"""

import argparse
import dataclasses
import json
import pathlib
import sys

from experiments.dual_lattice import plan_audit
from experiments.dual_lattice.completion_merge import MergeError, merge_records, plan_backing
from experiments.dual_lattice.run_lengths import (COMPLETIONS_PATH, DUAL_ROOT, PLAN_AUDITS_PATH, REPOSITORY_ROOT,
                                                  RunError, bit_lengths_of, parse_length_lines, sha256_of)

AUDITS_PATH = DUAL_ROOT / 'audit' / 'enumeration_audits.jsonl'
PRESERVED_BINARY = DUAL_ROOT / 'preserved' / 'tripal_dual_cuda.exe'
PRODUCTION_CONFIGURATION = 'production_gpu'


@dataclasses.dataclass
class TieOut:
    hex_length: int
    gaps: list
    enumeration_line: int = None
    oracle_line: int = None
    source: str = None
    sampled_prunes: int = None
    sample_exponents: list = None   # [(first depth, last depth, exponent)]
    verification: str = None
    binary_sha256: str = None
    length_lines_equal: int = 0


def read_jsonl(path):
    """[(1-based line number, record)] of a JSONL file; blank lines are skipped, the numbering is not."""
    text = pathlib.Path(path).read_text(encoding='utf-8')
    return [(number, json.loads(line)) for number, line in enumerate(text.splitlines(), 1) if line.strip()]


def build_source(identity, label, gaps):
    """The audit build's source identity, or None (with a gap) when it is not a clean, fault-free build."""
    identity = identity or {}
    source = identity.get('source')
    if not source or str(identity.get('fault')) != '0' or identity.get('working_tree_source') != source:
        gaps.append('%s: build identity %s is not a fault-free build of the working-tree source' % (label, identity))
        return None
    return source


def enumeration_source(audit, gaps):
    return build_source((audit.get('build_identity') or {}).get('gpu'), 'enumeration audit', gaps)


def oracle_source(audit, gaps):
    source = build_source(audit.get('build_identity'), 'oracle audit', gaps)
    for run in audit.get('runs') or []:
        dumped = ((run.get('native_dump') or {}).get('identity') or {}).get('build') or {}
        if dumped.get('source') != source or str(dumped.get('fault')) != '0':
            gaps.append('oracle audit: a dump reports build %s, not source %s' % (dumped, source))
    return source


def sample_exponents(audit, gaps):
    """The per-depth sample exponents all runs used, as contiguous (first, last, exponent) ranges."""
    configurations = {((run.get('native_dump') or {}).get('identity') or {}).get('sample_config', {}).get('rates')
                      for run in audit.get('runs') or []}
    if len(configurations) != 1 or None in configurations:
        gaps.append('oracle audit: runs disagree on or lack the sample rates: %s' % sorted(map(str, configurations)))
        return []
    pairs = sorted(tuple(int(part) for part in item.split(':')) for item in configurations.pop().split(','))
    ranges = []
    for depth, exponent in pairs:
        if ranges and ranges[-1][2] == exponent and ranges[-1][1] == depth - 1:
            ranges[-1] = (ranges[-1][0], depth, exponent)
        else:
            ranges.append((depth, depth, exponent))
    return ranges


def check_oracle_runs(audit, expected, gaps):
    """Sum of the prunes the oracle justified; every run must have passed and completed every bit length."""
    runs = audit.get('runs') or []
    if not runs:
        gaps.append('oracle audit: no runs')
    for run in runs:
        if (run.get('outcome') != 'pass' or run.get('convert_exit') != 0 or run.get('check_exit') != 0
                or run.get('completeness_problems')):
            gaps.append('oracle audit: run %s did not pass cleanly' % run.get('source'))
        if sorted(run.get('complete') or []) != expected:
            gaps.append('oracle audit: run %s completed %s, not %s' % (run.get('source'), run.get('complete'),
                                                                       expected))
    return sum((run.get('counts') or {}).get('justified', 0) for run in runs)


def check_plans(label, audit, backing, gaps):
    verified = audit.get('verified_plan_sha256') or {}
    if (audit.get('plan_verified') or {}).get('verifier') != plan_audit.VERIFIER_NAME:
        gaps.append('%s: plans not verified by %s' % (label, plan_audit.VERIFIER_NAME))
    for bits, plan in sorted(backing.items()):
        if verified.get(str(bits)) != plan:
            gaps.append('%s: B=%d verified plan %s, records rest on %s' % (label, bits, verified.get(str(bits)), plan))


def production_lines(audit, merged, read_text, gaps):
    """How many bit lengths of the production_gpu length lines equal the merged records."""
    configurations = [entry for entry in audit.get('configurations') or []
                      if entry.get('name') == PRODUCTION_CONFIGURATION]
    if len(configurations) != 1 or configurations[0].get('arguments'):
        gaps.append('enumeration audit: no single %s configuration without extra arguments'
                    % PRODUCTION_CONFIGURATION)
        return 0
    try:
        lines = parse_length_lines(read_text(configurations[0].get('raw_output') or ''))
    except (OSError, RunError) as error:
        gaps.append('enumeration audit: production length lines unreadable: %s' % error)
        return 0
    equal = 0
    for bits, entry in sorted(merged.items()):
        line = lines.get(bits)
        expected = (entry.nodes, entry.prunes, entry.leaves, sorted(entry.hits), entry.cut, True)
        found = line and (line.nodes, line.prunes, line.leaves, sorted(line.hits), line.cut, line.complete)
        if found != expected:
            gaps.append('B=%d: production length line %s, records %s' % (bits, found, expected))
        else:
            equal += 1
    return equal


def pair_gaps(enumeration, oracle, backing, merged, binary_hashes, read_text):
    """All gaps of one (enumeration, oracle) audit pair against the records, plus the facts to print."""
    gaps = []
    expected = sorted(backing)
    for label, audit in (('enumeration audit', enumeration), ('oracle audit', oracle)):
        if audit.get('failures') or sorted(audit.get('bit_lengths') or []) != expected:
            gaps.append('%s: failures %s or bit lengths %s' % (label, audit.get('failures'), audit.get('bit_lengths')))
        check_plans(label, audit, backing, gaps)
    sources = {enumeration_source(enumeration, gaps), oracle_source(oracle, gaps)}
    if len(sources) != 1:
        gaps.append('audits come from different audit sources: %s' % sorted(map(str, sources)))
    production = ((enumeration.get('binaries') or {}).get(PRODUCTION_CONFIGURATION) or {}).get('sha256')
    if {production} != binary_hashes:
        gaps.append('production binary %s, records and binary of record %s' % (production, sorted(binary_hashes)))
    facts = {'source': sources.pop() if len(sources) == 1 else None,
             'sampled_prunes': check_oracle_runs(oracle, expected, gaps),
             'sample_exponents': sample_exponents(oracle, gaps),
             'length_lines_equal': production_lines(enumeration, merged, read_text, gaps)}
    return gaps, facts


def tie_out_hex(hex_length, completions, plan_audits, audits, read_text, binary_of_record_sha256):
    """TieOut for one hex length. completions and plan_audits are record lists; audits is [(line, record)]."""
    result = TieOut(hex_length, [])
    expected = bit_lengths_of(hex_length)
    records = [entry for entry in completions if entry.get('hex_length') == hex_length]
    try:
        merged = merge_records(records, plan_audits)
        backing = {}
        for entry in records:
            backing.setdefault(entry['bit_length'], plan_backing(entry, plan_audits)[0])
    except MergeError as error:
        result.gaps.append('completion records do not merge: %s' % error)
        return result
    if sorted(merged) != expected or not all(entry.complete for entry in merged.values()):
        result.gaps.append('completion records cover %s, complete %s; expected all of %s'
                           % (sorted(merged), sorted(bits for bits, entry in merged.items() if entry.complete),
                              expected))
        return result
    result.verification = ('in-run' if all(entry.verification == 'in-run' for entry in merged.values())
                           else 'legacy-audit')
    binary_hashes = {entry.get('binary_sha256') for entry in records} | {binary_of_record_sha256}
    result.binary_sha256 = sorted(map(str, binary_hashes))[0] if len(binary_hashes) == 1 else None
    own = [(line, audit) for line, audit in audits
           if audit.get('hex_length') == hex_length and not audit.get('negative_control')
           and audit.get('record_type') in ('enumeration_audit', 'oracle_sample_audit')]
    for line, audit in own:
        if audit.get('outcome') != 'pass':
            result.gaps.append('audit record on line %d (%s) has outcome %s' % (line, audit['record_type'],
                                                                                audit.get('outcome')))
    passing = {kind: [(line, audit) for line, audit in reversed(own)
                      if audit['record_type'] == kind and audit.get('outcome') == 'pass']
               for kind in ('enumeration_audit', 'oracle_sample_audit')}
    if not passing['enumeration_audit'] or not passing['oracle_sample_audit']:
        result.gaps.append('missing a pass record: enumeration %d, oracle %d'
                           % (len(passing['enumeration_audit']), len(passing['oracle_sample_audit'])))
        return result
    first = None
    for enumeration_line, enumeration in passing['enumeration_audit']:   # latest first
        for oracle_line, oracle in passing['oracle_sample_audit']:
            gaps, facts = pair_gaps(enumeration, oracle, backing, merged, binary_hashes, read_text)
            if first is None:
                first = (enumeration_line, oracle_line, gaps, facts)
            if not gaps:
                first = (enumeration_line, oracle_line, gaps, facts)
                break
        if not first[2]:
            break
    result.enumeration_line, result.oracle_line, gaps, facts = first
    result.gaps.extend(gaps)
    for name, value in facts.items():
        setattr(result, name, value)
    return result


def describe(result):
    if result.enumeration_line is None:
        return 'hex %d: GAP: %s' % (result.hex_length, '; '.join(result.gaps))
    exponents = ' '.join('d%d-%d:s=%d' % entry for entry in result.sample_exponents or [])
    text = ('hex %d B=%d..%d: %s; enumeration line %d, oracle line %d, audit source %s; oracle checked %d sampled '
            'prunes; sample exponents %s; plans %s; binary %s; production length lines equal %d/4'
            % (result.hex_length, 4 * result.hex_length - 3, 4 * result.hex_length,
               'GAP' if result.gaps else 'tie-out pass', result.enumeration_line, result.oracle_line,
               (result.source or 'none')[:16], result.sampled_prunes or 0, exponents, result.verification,
               (result.binary_sha256 or 'mixed')[:16], result.length_lines_equal))
    return text + ''.join('\n  gap: %s' % gap for gap in result.gaps)


def repository_reader(root):
    return lambda relative: (pathlib.Path(root) / relative).read_text(encoding='utf-8', errors='replace')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--hex-from', type=int, required=True)
    parser.add_argument('--hex-to', type=int, required=True)
    parser.add_argument('--completions', default=str(COMPLETIONS_PATH))
    parser.add_argument('--plan-audits', default=str(PLAN_AUDITS_PATH))
    parser.add_argument('--audits', default=str(AUDITS_PATH))
    parser.add_argument('--binary', default=str(PRESERVED_BINARY), help='the preserved production GPU binary')
    arguments = parser.parse_args(argv)
    completions = [entry for _, entry in read_jsonl(arguments.completions)]
    plan_audits = [entry for _, entry in read_jsonl(arguments.plan_audits)] \
        if pathlib.Path(arguments.plan_audits).exists() else []
    audits = read_jsonl(arguments.audits)
    binary = pathlib.Path(arguments.binary)
    binary_sha256 = sha256_of(binary) if binary.is_file() else 'missing:%s' % binary.as_posix()
    results = [tie_out_hex(hex_length, completions, plan_audits, audits, repository_reader(REPOSITORY_ROOT),
                           binary_sha256)
               for hex_length in range(arguments.hex_from, arguments.hex_to + 1)]
    for result in results:
        print(describe(result))
    passed = [result for result in results if not result.gaps]
    print('tie-out: %d of %d hex lengths pass (hex %d..%d); sampled prunes checked %d; gaps %d'
          % (len(passed), len(results), arguments.hex_from, arguments.hex_to,
             sum(result.sampled_prunes or 0 for result in passed), sum(len(result.gaps) for result in results)))
    return 0 if len(passed) == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
