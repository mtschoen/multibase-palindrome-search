"""Merging of completion records of the GPU dual-lattice search, per bit length.

The search is MuditAtrey's certified palindrome search
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT). This module only sums the counts that our port printed;
it adds no search logic. Counts are Python integers throughout: an aggregate can pass 64 bits.
"""

import dataclasses

from experiments.dual_lattice import plan_audit


class MergeError(Exception):
    """Inconsistent completion records."""


@dataclasses.dataclass
class MergedLength:
    bit_length: int
    shard_total: int
    complete: bool
    missing_shards: list
    nodes: int
    prunes: int
    leaves: int
    hits: list
    cut: int
    verification: str = 'in-run'   # 'legacy-audit' when any shard is backed only by a later audit
    verifier_commits: list = dataclasses.field(default_factory=list)


def plan_backing(entry, audits):
    """What backs a record's plan: (hash, kind, verifier commit). kind is 'in-run' for a record whose own run
    verified the plans (marker present, hash equal to its plan_sha256), or 'legacy-audit' for a record from before
    plan verification whose recorded plan hash a successful audit by the current verifier reproduced. The legacy kind
    is weaker: the recorded hash was a snapshot taken before the run, with no check after it."""
    bits = str(entry['bit_length'])
    recorded = (entry.get('plan_sha256') or {}).get(bits)
    own = (entry.get('verified_plan_sha256') or {}).get(bits)
    if own:
        marker = entry.get('plan_verified') or {}
        if marker.get('verifier') != plan_audit.VERIFIER_NAME or not marker.get('git_commit'):
            raise MergeError('bit length %s: record has a verified hash but no plan_verified marker naming the '
                             'verifier %s and a commit' % (bits, plan_audit.VERIFIER_NAME))
        if own != recorded:
            raise MergeError('bit length %s: verified_plan_sha256 %s differs from plan_sha256 %s'
                             % (bits, own, recorded))
        return own, 'in-run', marker['git_commit']
    for audit in audits:
        if (audit.get('bit_length') == entry['bit_length'] and audit.get('verified') and recorded
                and audit.get('verified_plan_sha256') == recorded
                and audit.get('verifier') == plan_audit.VERIFIER_NAME and audit.get('git_commit')):
            return recorded, 'legacy-audit', audit['git_commit']
    raise MergeError('bit length %s shard %d/%d: no verified plan hash (run audit-plans for records from before plan '
                     'verification)' % (bits, entry['shard'], entry['shard_total']))


def merge_records(records, audits=()):
    """Merge completion records into {bit_length: MergedLength}. Raises MergeError on contradictions, on a record
    without a verified plan hash, on shards of one bit length that used different plans, and on the shards of a
    sharded group (shard_total > 1) that do not all name one frontier (frontier_depth, frontier_total)."""
    shards = {}
    frontiers = {}
    provenance = {}
    plans = {}
    kinds = {}
    commits = {}
    for entry in records:
        key = (entry['bit_length'], entry['shard_total'], entry['shard'])
        if not 0 <= entry['shard'] < entry['shard_total']:
            raise MergeError('bit length %d: shard %d outside 0..%d' % (key[0], key[2], key[1] - 1))
        plan, kind, verifier_commit = plan_backing(entry, audits)
        kinds.setdefault(key[0], set()).add(kind)
        commits.setdefault(key[0], set()).add(verifier_commit)
        plans.setdefault(key[0], set()).add(plan)
        if len(plans[key[0]]) > 1:
            raise MergeError('bit length %d: records used different plans: %s' % (key[0], sorted(plans[key[0]])))
        origin = (entry.get('git_commit'), entry.get('binary_sha256'),
                  (entry.get('plan_sha256') or {}).get(str(entry['bit_length'])), plan)
        provenance.setdefault(key[:2], set()).add(origin)
        if len(provenance[key[:2]]) > 1:
            raise MergeError('bit length %d (%d shards): records come from different binaries, commits or plans: %s'
                             % (key[0], key[1], sorted(provenance[key[:2]], key=str)))
        signature = (entry['nodes'], entry['prunes'], entry['leaves'], tuple(entry['hits']), entry['cut'])
        if key in shards and shards[key] != signature:
            raise MergeError('bit length %d shard %d/%d recorded twice with different counts: %s vs %s'
                             % (key[0], key[2], key[1], shards[key], signature))
        shards[key] = signature
        frontiers[key] = (entry.get('frontier_depth'), entry.get('frontier_total'))
    groups = {}
    for (bits, total, shard), signature in shards.items():
        groups.setdefault((bits, total), {})[shard] = signature
    merged = {}
    for (bits, total), by_shard in sorted(groups.items()):
        cuts = {signature[4] for signature in by_shard.values()}
        if len(cuts) > 1:
            raise MergeError('bit length %d: shards disagree on the cut: %s' % (bits, sorted(cuts, key=str)))
        if total > 1:   # the shards partition one frontier; an unsharded record covers the whole tree regardless
            shared = {frontiers[(bits, total, shard)] for shard in by_shard}
            if any(None in frontier for frontier in shared):
                raise MergeError('bit length %d: a sharded record does not name its frontier (frontier_depth, '
                                 'frontier_total)' % bits)
            if len(shared) > 1:
                raise MergeError('bit length %d: shards built different frontiers: %s' % (bits, sorted(shared)))
        missing = [shard for shard in range(total) if shard not in by_shard]
        hits = sorted({int(hit) for signature in by_shard.values() for hit in signature[3]})
        candidate = MergedLength(bits, total, not missing, missing, sum(s[0] for s in by_shard.values()),
                                 sum(s[1] for s in by_shard.values()), sum(s[2] for s in by_shard.values()),
                                 hits, cuts.pop(), 'in-run' if kinds[bits] == {'in-run'} else 'legacy-audit',
                                 sorted(commits[bits]))
        previous = merged.get(bits)
        if previous is None or (candidate.complete and not previous.complete):
            merged[bits] = candidate
        elif candidate.complete and previous.complete and (
                (candidate.nodes, candidate.prunes, candidate.leaves, candidate.hits)
                != (previous.nodes, previous.prunes, previous.leaves, previous.hits)):
            raise MergeError('bit length %d: complete runs with %d and %d shards disagree'
                             % (bits, previous.shard_total, total))
    return merged
