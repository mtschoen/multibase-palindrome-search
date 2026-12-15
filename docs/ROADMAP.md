# Roadmap

The 2026-11-02 Astra-led audit changed the practical next step: exact outside-in
pruning is now implemented and substantially reduces the work. See
[the audit narrative](AUDIT-2026-11-02.md), [results](RESULTS.md), and
[the pruning proof](VERIFICATION.md#exact-pruning-proof-and-independent-checks).
The problem remains open beyond the explicitly completed ranges.

Update: the practical route past 2^255 is now a CUDA port of MuditAtrey's
dual-lattice search, which searched hex lengths 118 to 128 (to 2^512, with the independent
re-audit passed); see [results](RESULTS.md#growth-past-2472) and
[the port's verification](VERIFICATION.md#the-dual-lattice-port-parity-controls-and-plan-verifier).
Sections 1 and 2 below describe the exact pruner and the meet-in-the-middle
idea and are partly superseded by it; the exact pruner remains the independent
implementation below 2^255.

## 1. Improve the exact search before extending enumeration

`experiments/exact_pruning.py` is the arbitrary-precision reference;
`experiments/exact_pruning_native.c` implements the same common-prefix rule
for up to 64 hexadecimal digits. Their tests compare node counts, branch
counts, leaf counts, covered assignments and hits, not merely zero hits.

The first Python run covered all four families through 56 hex digits, then
stopped partway through the length-57, leading-width-3 group at its cooperative
120-second budget. That incomplete group establishes no bound. The native port
reduces interpreter overhead. Its completed bounds are recorded separately.

Useful next experiments:

- Profile exact decimal conversion and traversal in the native implementation.
  Preserve agreement with the Python reference before claiming a new bound.
- Partition by disjoint outer prefixes for parallel CPU execution. Record the
  actual prefixes and completed groups so gaps cannot hide behind a grand total.
- Explore reachable suffix residues modulo powers of five. Unassigned hex digits
  affect these residues, so an internal node cannot compare its partial value
  directly with the required decimal suffix modulo `5^k`.
- Consider independently checkable certificates for rejected subtrees. A solver
  or tree certificate covers only its finite ranges unless another theorem
  supplies a global length bound.

An optional prefix-bucket predicate considers several possible decimal prefixes
when an interval straddles a prefix boundary. At the measured lengths it visited
10 to 11 percent fewer nodes but took 29 to 35 percent longer. It remains an
optional research comparison; `common` is the default. See
[the measurements](../experiments/BUCKET-PRUNING.md).

## 2. Meet in the middle remains an experiment

The dual-lattice certificate attacks the same subset-sum condition modulo `5^k`
that this section describes, but without tables: a multiplier from a lattice
reduction maps the possible subset sums into a window narrower than `5^k`, and a
required residue outside it rejects the subtree. MuditAtrey's engine and our
port use it; the experiment below is a different, table-based route and has not
been compared with it.

Fixing outer orbits can determine a decimal prefix and the low binary bits.
First reject disagreement between the reversed prefix and the fixed value
modulo `2^k`. The remaining necessary condition modulo `5^k` is a subset-sum
condition on the free orbit masks.

Split the remaining masks, retain every assignment sharing a residue, and reuse
the tables across outer assignments. Exact integer intervals must handle
ambiguous prefixes; a fixed number of high bits does not invariably determine
the same number of decimal digits.

The earlier roadmap's `2^(f/2)` estimate was per outer assignment. With `u`
outer choices and `f` inner choices, a simple implementation also pays for up
to `2^u` outer assignments and for matching pairs. Under a uniform-residue
heuristic, there are about `2^f / 5^k` pairs per outer assignment. Table reuse
and early modulo-`2^k` rejection can help, but neither the heuristic nor the
projected desktop reach is a proved complexity bound. Benchmark a complete
implementation against exact pruning before claiming an advantage.

## 3. The GPU enumerator remains an independent check

The corrected GPU implementation independently checks the pruned search. Its
survivor counter is wide enough for every configured launch, and its overflow
splitting has a real-kernel regression.

Enumeration still visits about `2^L` candidates at hex length L. The old
projections of days or years describe that algorithm, not a lower bound on the
cost of the mathematical problem. New multi-day runs should be justified by
what they add beyond exact pruning and independent checks.

## 4. What a nonexistence proof must add

The orbit/alphabet construction and pruning rejection rule are proved for
arbitrary mathematical lengths. Neither says that every length has no survivor.
A global proof still needs a uniform contradiction, a proved finite length
bound, or another argument covering every unsearched length.

Even-length decimal palindromes are divisible by 11, even-bit binary
palindromes by 3, and even-length hex palindromes by 17. These necessary
conditions do not by themselves conflict.

A fixed residue-only sieve has a specific limitation. For any modulus M and
base b, write `M = u*v`, where the prime factors of u divide b and `gcd(b,v)=1`.
Choose arbitrarily large t with `u | b^t` and `b^t = 1 mod v`. Then
`1 + b^t + ... + b^(v*t)` is a base-b palindrome congruent to 1 modulo M.
For b=16 it is also binary-palindromic; b=10 gives decimal palindromes in the
same residue. Thus comparing the possible residues of those two families
separately modulo any fixed finite collection of moduli cannot separate them.
Length-dependent or combined digit/carry arguments remain possible.

The random-digit model gives about `2^(-L)` expected hits at hex length L,
up to length- and endpoint-dependent factors. This motivates expecting more
empty searches, but gives neither a rigorous probability of existence nor a
proof that the solution set is empty.

Goins' 2009 theorem concerns equal digit counts in two bases; the unrestricted
representations here have different lengths. Berczes and Ziegler's 2014 work
bounds special structured families and does not settle this three-base problem.
Their papers are linked from the README. Carry analysis and exact constraints
remain research tools, not a completed proof or a promise that a proof is close.

## 5. Open items for the dual-lattice search

- Done: the independent re-audit of hex 118 to 128; the outcome is in
  [RESULTS.md](RESULTS.md#re-audit-of-hex-118-to-128).
- Deferred follow-ups from the re-audit review:
  - `audit_tieout.py` should report a gap, not crash, when an audit record's
    `sample_config` is null.
  - Add a test with `--task-cap` that reaches the CPU overflow branch.
  - Future audits should hash each raw output file, so the tie-out need not
    trust the length-line files as they stand.
  - Trim the header of `tripal_dual_cuda.cu` (505 lines, over the 500-line
    soft limit).
  - The extensionless `bin/tripal_dual_cpu` (sha256 ef8103b5..., ignored) is a
    stale build that no record cites; remove it when no session needs it.
- Close or accept the gaps listed in
  [VERIFICATION.md](VERIFICATION.md#gaps-and-assumptions), for example comparing
  the C orbit masks with `orbits.py` mask by mask, and recording the frontier
  size in completion records so shards of different frontiers cannot merge.
- The speedup over the reference engine is modest (about 1.7x over the eleven
  lengths measured), and cost does not grow monotonically with length, so each
  further length is known only by running it. New runs need a quiet machine and
  a complete merged record per length.
- A formal nonexistence argument is a separate research question; the searches
  here establish only finite ranges.
