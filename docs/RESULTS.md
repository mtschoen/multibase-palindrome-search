# Results

All runs used one AMD Ryzen 9 7950X3D machine (16 cores, 32 threads), Windows 11,
and an RTX 4090 where applicable. Original CPU enumeration used clang 22.1.0
with `-O3 -march=native`; the follow-up also used Python and nvcc. Enumeration
times are from each program's `done:` line; pruning timing conventions are
stated separately. Only the trivial hits 1, 3, 5, 7 and 9 were found.

## 2026-11-02: Astra-led audit and exact pruning

The complete bound is now **every integer below 2^255**, about 5.8e76.
All families completed through 63 hex digits, and the leading-1, 3, 5 and 7
families completed at length 64. Those are all possible binary/hex families
below 2^255. The native run was stopped at its agreed 18-minute process limit
during length 64, leading width 4 (digits 9/F). That group has no completion
record and is excluded; the full 2^256 range is not claimed.

| Follow-up run | Completed range | Covered assignments or enumerated candidates | Nontrivial hits | Time |
|---|---|---:|---:|---|
| Corrected GPU | all groups, 1..46 hex digits | 187,650,018,028,196 | 0 | 2,601.4 s |
| Python common-prefix pruning | all groups, 1..56 | 192,153,585,174,882,980 | 0 | 434.205 s completed-group traversal |
| Native common-prefix pruning | all groups, 1..63 | 30,744,573,469,067,487,908 | 0 | within the 1,080 s budget, including further length-64 work |
| Native common-prefix pruning | length 64, widths 1/2/3 | 9,223,372,041,149,743,104 | 0 | same run |
| Fresh original CPU enumeration | widths 1/2, 1..64 | 17,179,869,180 | 0 | 10.5 s |

Pruning coverage includes whole rejected subtrees, not individual candidate
checks. Through length 63 the native search visited 1,548,728,144 nodes and
examined 656,265,228 leaves. Every completed row matches the independent
closed-form assignment count. Every accounting/node/leaf/hit field agrees in
all 226 mutually completed Python/native groups, including all groups through
56. Python stopped partway through length 57, width 3 at its 120-second group
budget; that partial work is excluded.

The repaired GPU run completed all 184 groups with only hits 1, 3, 5, 7 and 9.
It returned 99,418,342 survivors: 44,324 short numbers, 314,763 with mirrored
nine-digit ends, and 99,059,255 rounding fall-throughs. All 32 historical
group/candidate/survivor tuples at lengths 39..46 match exactly. Length 46
again required 14 buffer splits and returned 62,754,676 survivors. The fresh
run therefore confirms the original published bound: the counter defect did
not change those recorded normal-search results.

The follow-up used Python 3.13, clang, and nvcc 13.2 on the same machine.
Measurements are single observations under concurrent load, not timing guarantees.

```powershell
.\build_cuda.bat check
bin/tripal_cuda.exe 1 46
python -B -u experiments/exact_pruning.py 1 64 --budget-seconds 120
clang -O3 -Wall -Wextra --rtlib=compiler-rt -o bin/exact_pruning_native.exe experiments/exact_pruning_native.c
bin/exact_pruning_native.exe 1 64
```

The last command was supervised with a 1,080-second process limit. The
supervisor stopped it and returned 124; only its flushed completion rows count.
To reproduce just the complete all-family range, use `1 63`; the additional
completed groups are `64 64 --leading-bits 1 2 3`. Raw output remains ignored
under `bin/`. See [the Astra audit narrative](AUDIT-2026-11-02.md) and
[the exactness argument](VERIFICATION.md).

## Original enumeration coverage

| Program | Range | Candidates tested | Non-trivial hits | Wall time |
|---|---|---|---|---|
| tripal | every integer below 2^32 | 4,294,967,295 | 0 | 0.2 s |
| tripal | every integer below 2^40 | 1,099,511,627,775 | 0 | 37.9 s |
| tripal_hex | hex palindromes below 2^64 | 8,589,934,590 | 0 | 1.6 s |
| tripal128 | base 2 + 16 palindromes, 1 to 32 hex digits | 11,453,508,260 | 0 | 23.3 s |
| tripal_wide | 1 to 32 hex digits | 11,453,508,260 | 0 | 14.8 s |
| tripal_wide | 33 to 36 hex digits | 171,799,478,272 | 0 | 229.5 s |
| tripal_wide | 37 to 38 hex digits | 549,756,862,464 | 0 | 688.8 s |
| tripal_wide | 39 to 64 hex digits, leading digits 1 and 3 only | 17,177,772,032 | 0 | 11.1 s |
| tripal_cuda (RTX 4090) | 1 to 32 hex digits | 11,453,508,260 | 0 | 0.2 s |
| tripal_cuda (RTX 4090) | 39 to 45 hex digits | 116,548,705,976,320 | 0 | 1,599.6 s |
| tripal_cuda (RTX 4090) | 46 hex digits | 70,368,752,566,272 | 0 | 960.4 s |

These original runs covered every integer below 2^184 (46 hex digits, about
2.5e55), plus the leading-digit 1 and 3 subsets to 2^256. The newer exact-pruning
bound is stated above.

The GPU run for 39 to 45 was one invocation of `bin/tripal_cuda 39 46`; it
completed every group through hex length 45 and then stopped at the first
length-46 group because a launch chunk overflowed the survivor buffer, which the
program treated as a fatal error rather than dropping candidates. The per-group
lines in its log give the counts above. Length 46 was then run separately with
the chunk-splitting fallback, which split one dense pocket of fall-through
candidates 14 times before every piece fit; the host verified 62,754,676
survivors for that length, of which 105,145 had genuinely mirrored nine-digit
ends and none was a full palindrome.

## Candidate counts by group

The orbit construction yields these candidate counts per (hex length L,
leading bits b). They are useful for checking an independent implementation.

| L | b = 1 (digit 1) | b = 2 (digit 3) | b = 3 (digits 5, 7) | b = 4 (digits 9, F) |
|---|---|---|---|---|
| 33 | 65,536 | 65,536 | 8,589,934,592 | 8,589,934,592 |
| 34 | 65,536 | 65,536 | 8,589,934,592 | 8,589,934,592 |
| 35 | 131,072 | 131,072 | 34,359,738,368 | 34,359,738,368 |
| 36 | 131,072 | 131,072 | 34,359,738,368 | 34,359,738,368 |
| 37 | 262,144 | 262,144 | 137,438,953,472 | 137,438,953,472 |
| 38 | 262,144 | 262,144 | 137,438,953,472 | 137,438,953,472 |

Pattern: for b = 3 and b = 4 the count is 2^L when L is odd and 2^(L-1) when L
is even. The b = 1 and b = 2 groups grow by a factor of 2 every two hex digits,
which is why Regan could reach 64 hex digits for them in 2010 and why the same
run takes 11 s here.

Sanity checks on totals: the hex palindrome count below 2^64 is exactly
2 * (16^8 - 1) = 8,589,934,590, matching the closed form. Candidates visited
equals candidates planned in every completed run. Equality alone does not rule
out overlaps or gaps; the partition proof and independent list comparisons
provide the additional evidence.

## Throughput

tripal_wide processes about 8.0e8 candidates per second on this machine, about
20 ns per candidate per physical core. The 37 to 38 chunk is the reference
measurement: 549,756,862,464 candidates in 688.8 s.

tripal_cuda processes about 7e10 candidates per second on the RTX 4090, roughly
90 times the CPU program. Per hex length in the 39 to 45 run, both large groups
together: 39 in 15.2 s, 41 in 60.5 s, 43 in 239.7 s, 45 in 969.4 s, 46 in 960.4 s.

Survivor counts per group in the GPU run vary by two orders of magnitude (3,331
to 7,446,010) because fall-through candidates share leading-bit prefixes and are
passed to the host in blocks; this is conservative and does not affect
correctness, but it is why the survivor buffer needs the chunk-splitting
fallback.

## Commands

```
bin/tripal                          # every integer below 2^32
bin/tripal 1099511627776            # every integer below 2^40
bin/tripal_hex 16                   # hex palindromes up to 16 hex digits
bin/tripal128 32                    # orbit construction, 1 to 32 hex digits
bin/tripal_wide 1 32
bin/tripal_wide 33 36
bin/tripal_wide 37 38
bin/tripal_wide 39 64 32 12         # 32 threads, leading bits 1 and 2 only
```

## Performance after exact pruning

The old enumeration projections do not predict the new search's cost. Exact
pruning rules out whole subtrees instead of visiting every candidate. These are
measured results, with different scopes and timing conventions stated explicitly:

| Completed scope | Exact implementation | Measured time |
|---|---|---|
| Length 48 alone, all families | Native C | 1.587 s process wall time |
| Length 56 alone, all families | Native C | 31.812 s process wall time |
| All lengths 1..46 | Python common-prefix | 27.964 s traversal |
| All lengths 1..56 | Python common-prefix | 434.205 s traversal |
| All lengths 1..63, plus length-64 widths 1/2/3 | Native C | completed within an 18-minute run that also spent time on the unfinished final group |

In particular, length 56 alone took about 32 seconds on one CPU process rather
than the old enumerator's projected 12 GPU days for that length. These are
different algorithms, not an improvement in candidates enumerated per second.
The native run did not finish length-64 width 4 (digits 9/F), so there is no
measured time here for completing the entire 64-digit range.

No reliable larger-length projection has been established for pruning. Branch
survival depends strongly on the length, digit family, and decimal boundaries;
the old doubling-per-digit rule does not transfer. The experiment notes contain
the benchmark commands and single-measurement limitations.

### Historical projections for exhaustive enumeration

For the original enumerators, each additional hex digit for the 5, 7, 9, F
subsets doubles the work on average. The estimates below use about 8e8 candidates
per second on the 16-core CPU and 7e10 on the RTX 4090. Counts cover the dominant
5/7/9/F families and are **per single length**, not per pair. Earlier versions
labeled rows "47 and 48" etc.; enumerating both lengths costs roughly twice
the listed amount. These remain historical comparisons, not pruning forecasts.

| Single hex length | Candidates per length | 16-core CPU estimate | RTX 4090 estimate |
|---|---|---|---|
| 47 or 48 | 2^48 | 4.1 days | 67 min |
| 49 or 50 | 2^50 | 16.3 days | 4.5 h |
| 51 or 52 | 2^52 | 65 days | 18 h |
| 55 or 56 | 2^56 | 2.9 years | 11.9 days |
| 63 or 64 | 2^64 | about 730 years | about 8.4 years |

## Growth past 2^472

The dual-lattice search (bases 2, 10 and 16 jointly) is the method and engine of
MuditAtrey's certified search,
<https://github.com/MuditAtrey/palindromes-2-10-16>, whose published results stop
at hex length 118 (2^472). This repository ported it to CUDA and ran hex lengths
118 to 128 (bit lengths 469 to 512) with both his reference engine (CPU, 32
threads under WSL) and the CUDA build (RTX 4090), comparing counts per bit
length. Each hex length covers four bit lengths. Hex 118 reproduces his
published node total exactly.

| Hex length | Bit lengths | Nodes | Prunes | Leaves | Hits | Reference engine (s) | GPU (s, approx.) | Reference and GPU counts match per bit length |
|---|---|---|---|---|---|---|---|---|
| 118 | 469-472 | 52466688904 | 39350016679 | 0 | 0 | 372.0 | 243 | yes |
| 119 | 473-476 | 13003631048 | 9752723273 | 0 | 0 | 96.7 | 66 | yes |
| 120 | 477-480 | 25322339642 | 18991754732 | 0 | 0 | 251.4 | 151 | yes |
| 121 | 481-484 | 17180310058 | 12885232526 | 0 | 0 | 143.6 | 94 | yes |
| 122 | 485-488 | 52082437756 | 39061828311 | 0 | 0 | 400.9 | 282 | yes |
| 123 | 489-492 | 67858125114 | 50893593836 | 0 | 0 | 543.5 | 335 | yes |
| 124 | 493-496 | 115691338124 | 86768503590 | 0 | 0 | 833.9 | 554 | yes |
| 125 | 497-500 | 125437538202 | 94078153653 | 0 | 0 | 1006.6 | 699 | yes |
| 126 | 501-504 | 130966069158 | 98224551869 | 0 | 0 | 1430.6 | 758 | yes |
| 127 | 505-508 | 130355356756 | 97766517567 | 0 | 0 | 1593.5 | 747 | yes |
| 128 | 509-512 | 93837729722 | 70378297293 | 0 | 0 | 1027.6 | 582 | yes |

Reference seconds are the total line of the reference engine's output. GPU
seconds are approximate: the GPU run prints no wall time, so each value is the
modification time of the GPU output file minus that of the reference output file
(the GPU run starts right after the reference run ends). Node totals across the
eleven lengths sum to 824201564484; sums use arbitrary-precision integers.

### Growth is not monotone

The node count does not grow steadily with length. Hex 119 (13.0e9 nodes) is
below hex 118 (52.5e9); hex 121 (17.2e9) is below hex 120 (25.3e9); the count
then climbs to 131.0e9 at hex 126, and hex 128 (93.8e9) is below hex 127
(130.4e9). Over hex 119 to 128 the largest total is about 10 times the
smallest, with no monotone trend, and no length cost more than about 27 minutes
of reference time. The earlier projection of about 3x more work per additional hex
length was far too pessimistic.

### GPU speed relative to the reference engine

The GPU time per length was 1.4 to 1.9 times shorter than the reference
engine's 32-thread time (2.1 times at hex 127, which may have carried other load
on the machine). Over the eleven lengths the reference engines took 7700.3 s
and the GPU runs about 4511 s, a ratio of about 1.7. At hex 100 and 104, timed
as whole processes, the ratio was 1.16 to 1.31. The port is a modest speedup,
not an order of magnitude, and the speedup does not change the counts.

### Timing caveats

- Reference times are 32 threads on a shared desktop, not an isolated machine.
- Hex 118 to 126 were run on 2026-12-08 in a window judged quiet (GPU 2 percent,
  CPU 17 percent).
- Hex 127 may carry load from CI runners that were busy on the machine around
  00:47 PST 2026-12-09. Hex 128 ran after those runners were drained.
- Counts are unaffected by load; only times are.

### Reproduction

```
python -B -m experiments.dual_lattice.run_lengths run --hex-from H --hex-to H --dump-plans --timeout N
python -B -m experiments.dual_lattice.verify_plan <plan file>
```

`--dump-plans` runs the full reference engine, which doubles as the
cross-check against the GPU counts. The second command is the independent plan
verifier. Raw logs and completion records stay under ignored `bin/`.

### What is and is not claimed

Claimed: for each of hex 118 to 128 the GPU search wrote explicit completion
records for all four bit lengths, with nodes, prunes and leaves identical per
bit length to our build of the reference engine, 0 leaves and 0 hits, and every
plan passed the independent verifier. The runs cover up to 2^512 and passed the
re-audit below. 2^512 is not stated here as a final certified bound: the audits
are sampled or structural checks, not a formal proof (see the gap list in
[VERIFICATION.md](VERIFICATION.md#gaps-and-assumptions)).

Hex 119 to 128 (bit lengths 473 to 512) are new lengths, beyond the hex 118
(2^472) end of his published results; hex 118 reproduces his published row. The
combined range below 2^512 also rests on his published results for lengths below
118, which this repository did not re-run beyond the parity checks in
[VERIFICATION.md](VERIFICATION.md#the-dual-lattice-port-parity-controls-and-plan-verifier).

The independent soundness audit (docs/VERIFICATION.md, section "Soundness of the
dual-lattice search prunes") was applied to these lengths; its outcome follows.

### Re-audit of hex 118 to 128

Every hex length from 118 to 128 (bit lengths 469 to 512, four per hex length)
has one enumeration conservation audit and one prune-oracle sample audit, both
on the production binaries of record. Each audit record has outcome `pass`, 0
failures and is not a negative control; no `audit_mismatch` line appears in any
record or log. Hex 119 is from commit ad5f93f; the other ten lengths are from
52f4780. All pairs share one fault-free audit source (sha256 prefix
55e8ab07961c0dda) and the production GPU binary 38f92b83...

| hex | enumeration audit | oracle sample audit | sampled prunes checked | sample exponent s (depths 9 to 64) | enumeration record line | oracle record line |
|---|---|---|---|---|---|---|
| 118 | pass | pass | 10282 | 22 | 118 | 119 |
| 119 | pass | pass | 9795 | 20 | 112 | 113 |
| 120 | pass | pass | 9374 | 21 | 116 | 117 |
| 121 | pass | pass | 12382 | 20 | 114 | 115 |
| 122 | pass | pass | 9738 | 22 | 120 | 121 |
| 123 | pass | pass | 12577 | 22 | 122 | 123 |
| 124 | pass | pass | 11139 | 23 | 126 | 127 |
| 125 | pass | pass | 11725 | 23 | 128 | 129 |
| 126 | pass | pass | 12170 | 23 | 132 | 133 |
| 127 | pass | pass | 11997 | 23 | 130 | 131 |
| 128 | pass | pass | 8810 | 23 | 124 | 125 |

A node at depth d is sampled with probability 2^-s. Depths 1 to 8 (the shallowest
levels) were sampled at rate 1, that is every node there was checked
(`s=0` in every tie-out line). The record lines are 1-based lines of
`bin/dual_lattice/audit/enumeration_audits.jsonl`.

Tie-out: `audit_tieout` ties each pair of audits to the completion records
(plan hash, binary hash, and the production length lines in nodes, prunes,
leaves, hits and cut at all four bit lengths). Result: 11 of 11 hex lengths
pass, 0 gaps, 119989 sampled prunes checked in total. The tie-out reads the
raw length-line files as they stand; the audit records do not hash them.

Merge summary for hex 118 to 128: 44 bit lengths (469 to 512) complete, all
`shards=1`, `cut=12`, total nodes over complete bit lengths 824201564484,
0 hits, 0 leaves. Bit lengths 469 to 508 carry `verification=legacy-audit`
(verifier commit 52f4780) and 509 to 512 carry `verification=in-run`.

Each binary of record is preserved before any rebuild under
`bin/dual_lattice/preserved/` (ignored): `tripal_dual_cuda.exe` sha256
38f92b8375f8609c2b02c55cc64ba7dc403c7709e27deaa0ae8ca9c44097cf2d and
`tripal_dual_cpu.exe` sha256
8dd68605b3dc378604aaade76a27b66030ffd7098ce4d33177d6ff84836d79a9.

Reproduction (read-only, seconds, from the repository root):

```
python -B -m experiments.dual_lattice.audit_tieout --hex-from 118 --hex-to 128
python -B -m experiments.dual_lattice.run_lengths merge --hex-from 118 --hex-to 128
```

The first prints one line per hex length and the summary
`tie-out: 11 of 11 hex lengths pass (hex 118..128); sampled prunes checked 119989; gaps 0`.
The second prints one line per bit length and
`total nodes over complete bit lengths: 824201564484`. The audits themselves
are run with `experiments/dual_lattice/enumeration_audit.py` and
`oracle_sample_audit.py` (see `experiments/dual_lattice/README.md`); their
raw logs and records stay under ignored `bin/`.

Leaves were 0 at every one of these lengths, so every branch ended in a prune
and the result rests on the prune rules and the enumeration, which is what the
audit examines.
