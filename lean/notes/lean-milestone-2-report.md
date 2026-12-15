# Lean proof, milestone 2 report

Status: DONE, with one shortfall. The incremental-prefix and table changes gave little single-thread speedup; the
measured gains come from Rule 2, tasks and running under Linux. Hex 100 was counted but is not a theorem: its native
run takes more than 20 minutes on Windows.

Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof` (local only, not
pushed). Commit `405245f` "Add Lean proof milestone 2: fast checker with Rule 2 and task parallelism", on top of
milestone 1 (`0857234`). A clean `lake build` passes and `AxiomReport.lean` shows no `sorryAx`.

## Versions

Unchanged: toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0`. I installed the same Lean toolchain under WSL
(Ubuntu-24.04, `~/.elan`) for measurement only. The WSL copy is a Mathlib-free build of `TriPalChecker` plus `Bench`
in `~/tripal-bench`; all proofs and theorems are built natively on Windows.

## What changed

Checker version 2 is in `lean/TriPalChecker/Search.lean`, alongside version 1. It is proved sound directly rather than
by equivalence with version 1.

- **Tables per bit length:** powers of 16, 10 and 2, middle widths and their decimal digit counts (used as the
  exponent-search start), and viable digits indexed by depth and previous digit.
- **Incremental reversed prefix:** `Prefix` carries the exponent, quotient, length and reversal. A child extends it
  as `rev(q) = rev(q') + 10^p' * revLoop (q mod 10^j) j 0` whenever `q / 10^j = q'`, and rebuilds it otherwise. Proof:
  `reversed_extend` plus `PrefixOk` on the candidate's path.
- **Rule 2:** a plan supplies `(depth, K, lambdas)` per level. The checker builds the orbit masks of the deeper levels
  itself (`classMasks`, `pairWeight`, `deeperMasks`) and computes each window's shift and bound (`windowStats`). It
  never reads the plan's `negabs` or `span`. Proof:
  - the deep part of `n` is a subset sum of those masks (`Candidate.deep_subsetSum`, using bit symmetry within each
    digit, checked by `decide`);
  - any window computed this way bounds every subset sum (`windowStats_bound`);
  - `n ≡ R (mod 5^K)` holds for `K ≤ p` (`PrefixOk.suffix`), and `target_eq` turns that into the checker's target.

  So any plan is sound; a wrong plan only loses pruning. As a diagnostic, the bench recomputes each plan's windows and
  compares them with the file: every window of every plan used matched (for example 221/221 at bits 472 and 157/157
  at bit 319).
- **Tasks:** `visitParallel` spawns a `Task` per subtree at the split depth and combines results with my own
  `gatherTasks`, built from `Task.bind` and `Task.map`. Core's `Task.mapList.go` is not exported, so I could not
  reason about it. `searchParallel_eq : searchParallel plan split bits = search plan bits` is a plain proof, because
  `Task.spawn`, `map` and `bind` are defined as their pure results.
- Fixed-width arithmetic was not attempted (see Concerns).

## Theorems proved (no `sorry` anywhere)

Milestone 1 is unchanged: Theorem A for `16 ≤ n < 2^16` (kernel only) and Theorem B for `16 ≤ n < 2^176`.

New, in `lean/TriPalProofs/Rule2Theorems.lean`. Each one has the shape
`theorem T (n : ℕ) (h1 : lo ≤ n) (h2 : n < hi) : ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)`:

- `noTriPalindromeHex24`: `2^92 ≤ n < 2^96`
- `noTriPalindromeHex64`: `2^252 ≤ n < 2^256`
- `noTriPalindromeHex80`: `2^316 ≤ n < 2^320`

Each rests on one labelled `native_decide`: `noHitsHex24/64/80 : noHitsWithPlans planHexNN 8 first 4 = true`. The plans
are in the generated `lean/TriPalChecker/PlanData.lean` (from `bin/dual_lattice/parity_plans/{20-24,64-64,80-80}` in
the gpu-dual-lattice worktree, with each file's SHA-256 recorded). The three native runs together take about 29 s in
`lake build`.

Supporting theorems (`lean/TriPalProofs/SearchSound.lean`, `SearchFacts.lean`, `SearchControls.lean`):

```lean
theorem searchParallel_complete {n : ℕ} (hpos : 0 < n) (h : IsTriPalindrome n) (plan : List PlanLevel)
    (split : ℕ) : n ∈ (searchParallel plan split (Nat.digits 2 n).length).hits
theorem searchParallel_eq (plan : List PlanLevel) (split bits : ℕ) :
    searchParallel plan split bits = search plan bits
theorem noHitsWithPlans_sound {plans : ℕ → List PlanLevel} {split first count : ℕ} (hfirst : 0 < first)
    (h : noHitsWithPlans plans split first count = true) (n : ℕ) (h1 : 2 ^ (first - 1) ≤ n)
    (h2 : n < 2 ^ (first + count - 1)) : ¬ IsTriPalindrome n
theorem searchReportsSmallHits : (search [] 1).hits = [1] ∧ ... ∧ (search [] 4).hits = [9]   -- decide +kernel
theorem searchParallelReportsNine : (searchParallel [] 0 4).hits = [9]
```

## Axiom output (`lake env lean AxiomReport.lean`)

```
'TriPal.noTriPalindromeKernel' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.noTriPalindrome' depends on axioms: [propext, Classical.choice, Quot.sound,
 TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1]
'TriPal.searchParallel_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.searchParallel_complete' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.noHitsWithPlans_sound' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.searchReportsSmallHits' depends on axioms: [propext, Classical.choice]
'TriPal.searchParallelReportsNine' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.noTriPalindromeHex24' depends on axioms: [propext, Classical.choice, Quot.sound,
 TriPal.noHitsHex24._native.native_decide.ax_1_1]
'TriPal.noTriPalindromeHex64' depends on axioms: [... same, TriPal.noHitsHex64._native.native_decide.ax_1_1]
'TriPal.noTriPalindromeHex80' depends on axioms: [... same, TriPal.noHitsHex80._native.native_decide.ax_1_1]
axiom TriPal.noHitsHex80._native.native_decide.ax_1_1 :
  decide (TriPal.noHitsWithPlans TriPal.planHex80 8 317 4 = true) = true
```

Running `git grep -n "by native_decide" -- 'lean/*.lean'` lists exactly four theorems: `noHitsBelow2Pow176`,
`noHitsHex24`, `noHitsHex64` and `noHitsHex80`.

## Throughput, before and after

Timings are rough. The machine has 16 cores and 32 threads, and other jobs, including the GPU lane's processes, were
sharing the CPU.

The full-width sample is bit length 472 (hex 118) with the hex 118 run plans. It takes every 1500th of the 199,011
nodes at depth 20, which gives 133 subtrees searched completely: 21,224,972 nodes and 15,918,862 prunes, with counts
identical in every run.

Measured with `lake exe bench sample 472 PLANS 20 1500 [24]`:

| Checker | Platform | 1 thread | 32 threads (tasks below depth 24) |
|---|---|---:|---:|
| version 2 with plan | WSL (Linux) | 153,577 nodes/s | **2,093,811 nodes/s** (13.6x) |
| version 2 with plan | Windows native | 28,880 nodes/s | 589,762 nodes/s (20x) |

Before, on the same full-width region. Version 1 has no Rule 2, so its tree below depth 20 is far too large to run,
so I compared on deep subtrees: every 200th of the 1,763 depth-40 nodes below the sample, 9 subtrees. Measured with
`lake exe bench compare 472 PLANS 20 1500 40 200` under WSL on one thread:

| Checker | Nodes | Nodes/s |
|---|---:|---:|
| version 1 (milestone 1) | 705,252 | 44,866 |
| version 2 without plan (same tree) | 705,252 | 39,732 |
| version 2 with plan | 56 | (tree 12,600x smaller) |

On Windows at bits 160..166 (no plans), version 1 ran at about 137k nodes/s and version 2 at 140k to 148k nodes/s.

Conclusion: the incremental prefix and the tables did not speed up the per-node cost. At these sizes the per-node
cost is dominated by `Nat` big-number allocation, which runs at about 400 ns per operation natively on Windows. The
real gains are:

- Rule 2, which shrinks the tree by orders of magnitude;
- tasks, which give 13.6x under WSL and 20x on Windows;
- Linux, where big-number arithmetic is about 5x faster than native Windows at full width.

## Projection for hex 118 to 126

The C records give 600,008,478,006 nodes. That figure uses cut 12, but at hex 100 the cut-0 and cut-12 counts are
identical, so I treat it as the Lean tree size. At the bit-472 sample rates:

- WSL, 32 threads: 600e9 / 2.09e6 = **79.6 h wall**. On one thread: 600e9 / 153,577 = **1,085 thread-hours**, or
  about 1,270 physical core-hours at the 32-thread rate on 16 cores.
- Windows native: 282.6 h wall on 32 threads, or 5,771 thread-hours.
- Hex 118 to 128 (824e9 nodes): 109 h wall under WSL.

Caveats:

- The rate comes from one bit length. Lengths 124 to 126 have more limbs and may be slower.
- The 20-minute command limit means about 240 chunks of 2.5e9 nodes under WSL, each needing its own proved frontier
  split (not built yet).
- `native_decide` runs where `lake build` runs. Using the WSL speed for the theorems needs the proof build under
  Linux, with Mathlib's cache fetched there.

## Count cross-checks

Every comparison is per bit length:

- **Version 2 without plans against version 1:** identical nodes and hits for bits 1 to 176. Version 1 already
  matched the repository Python for these bits.
- **Version 2 with plans against `tripal_dual_cpu --cut 0`:** identical nodes and prunes. The C binary was built from
  this worktree's sources (`bin/tripal_dual_cpu.exe`), using the gpu-dual-lattice worktree's
  `bin/dual_lattice/parity_plans`:
  - bits 1 to 120 (plans `1-30`), all lengths;
  - hex 20 to 24 (bits 77 to 96, for example bit 95: 790 nodes, 593 prunes);
  - hex 64 (bit 255: 752,754 / 564,566; bit 256: 494,898 / 371,174);
  - hex 80 (bit 319: 13,931,302 / 10,448,477; bit 320: 2,867,426 / 2,150,570);
  - hex 100 under WSL with 32 threads (311,300,640 nodes in 246 s; bit 399: 238,994,566 / 179,245,925; bit 400:
    72,306,062 / 54,229,547).
- **Hex 100 against the completion records** (`completions.jsonl`, two shards with cut 12, summed): the same node
  and prune totals per bit length, with plan SHA-256 values equal to the records'.
- **Without the cut:** I compared against `--cut 0`. The cut only resets the prefix at depth 12, which disables
  Rule 2 at that node; at hex 100 it made no difference.

## Open `sorry`s

None.

## Concerns

- **No hex 100 theorem.** The Windows native run went past 30 minutes before I killed it, under the 20-minute rule.
  Under WSL it takes 246 s. A hex 100 or larger theorem needs the proof build under Linux, or chunking.
- **Fixed-width arithmetic is not done, and it is the next lever.** The remaining per-node cost is `Nat` allocation:
  about 400 ns per big-number operation on Windows, and roughly 5x less under WSL. A proved limb or Montgomery layer
  for the Rule 2 window arithmetic is the obvious next step. It is a substantial proof (it is Gap 1 in the Carbon
  consultation).
- **Tasks under `native_decide`.** Theorem C's native evaluation runs tasks, so its trusted base now includes Lean's
  task scheduler (noted in the README).
- **Leftovers outside the branch:** the WSL install (`~/.elan`, about 500 MB) and `~/tripal-bench`. They are outside
  the repository and can be removed with `rm -rf ~/.elan ~/tripal-bench` in WSL.
- During measurement, one of my benchmark commands ran past 20 minutes: a runaway A/B variant without pruning, which
  I killed. That was a rule slip on my part; nothing was affected.
- Rule 3 (mod 11) is still omitted. It is not needed for counts, because C counts failed leaves as prunes either way.

## Recommended milestone 3

1. Build the proofs under Linux (WSL, with Mathlib's cache) so that `native_decide` runs at the Linux speed, and
   certify hex 100 as a test.
2. Add a proved frontier split. Generated chunk theorems, each a `native_decide` over a slice of the depth-c frontier,
   would be glued by a lemma that the frontier covers every node. Size the chunks to under 20 minutes (about 2.5e9
   nodes). Then run hex 119, the cheapest heavy length at 1.3e10 nodes, which is about 2 h on 32 threads.
3. Reduce big-number cost in the Rule 2 inner loop: per-node precomputation of `lambda * base` (as the C code does)
   and per-digit `lambda * f_c mod Q` tables, then possibly a proved fixed-width residue type. Measure again before
   committing to the hex 118 to 126 run, which is about 80 h at today's WSL rate.
