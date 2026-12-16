# Lean proof, milestone 3 report

Status: DONE, with one shortfall. The per-node speed gain is modest (+7% on one thread, +22% on 32 threads), because
the remaining cost is GMP object allocation, which only a proved fixed-width layer would remove.

Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof` (local only, not
pushed). The milestone 3 commit is the one adding this file (see `git log`). Every long command ran under `timeout`;
none exceeded 20 minutes.

## Versions and builds

- Toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0`, unchanged.
- **Windows build:** from `lean/`, `lake build` builds every theorem except hex 100 and passes. The Rule 2 theorems
  now run through the fast parallel step. Axiom report: `lake env lean AxiomReport.lean`.
- **WSL build:** Ubuntu-24.04, elan in `~/.elan`, checkout in the WSL home directory at `~/lean-proof`. This is a
  clone of the main repository's `lean-proof` branch, not a path on `/mnt/c`. The one command is in
  `lean/README.md`. Measured on this box: `lake exe cache get` fetched Mathlib, the default `lake build` takes 65 s
  (112 s for the milestone 2 tree on the first build), and `lake build TriPalHex100` takes 119 s.
- For profiling only, I installed `linux-tools-generic` and `linux-perf` in WSL with passwordless sudo.

## What changed

1. **Fast child step** (`TriPalChecker/Search.lean`: `childOutcomeFast`, `visitFast`; proof:
   `TriPalProofs/FastEquality.lean`, `Tables.visitFast_eq`).
   - The node value and the Rule 2 base `(R - value) mod Q` are computed once per node.
   - A child's Rule 2 target is `(base - digitTerm) mod Q`, with `digitTerm = digit * pairWeight mod Q` taken from a
     per-level table, so a child discarded by Rule 2 never builds its 500-bit value.
   - The child value is `nodeValue + digit * pairWeight`.
   - The exponent search returns the quotient it already computed.
   - Proved equal to the milestone 2 step: the same `Count` (hits, nodes and prunes) on every node with consistent
     depth. `searchParallel` now runs `visitFast`, and `searchParallel_eq` goes through `visitFast_eq`.
2. **Proved frontier chunks** (`chunkClear`, `Tables.frontier`; proof: `TriPalProofs/ChunkSound.lean`).
   - `chunkClear plan split bits depth start stop last` checks the subtrees of a slice of the depth-`depth` frontier
     as tasks.
   - `chunkClear_compose` (kernel-checked) glues `[start, stop)` with `[stop, end)`.
   - `chunkClear_sound` turns `[0, end)` into `BitLengthClear bits`. The real path's depth-`d` node is in the
     frontier (`Candidate.mem_frontier`).
   - `range_of_bitLengths` and `noHitsWithPlans_single` assemble ranges.
3. Bench modes:
   - `chunks` gives per-chunk node and prune counts plus the nodes above the frontier;
   - `profile` gives work statistics;
   - `fast` runs the fast serial search.

## Theorems (no `sorry` anywhere)

Unchanged:

| Theorem | Range |
|---|---|
| A | `16 ≤ n < 2^16` |
| B | `16 ≤ n < 2^176` |
| C (hex 24) | `2^92 ≤ n < 2^96` |
| C (hex 64) | `2^252 ≤ n < 2^256` |
| C (hex 80) | `2^316 ≤ n < 2^320` |

New, Theorem D (`lean/TriPalHex100.lean`, Linux build):

```lean
theorem noTriPalindromeHex100 (n : ℕ) (h1 : 2 ^ 396 ≤ n) (h2 : n < 2 ^ 400) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)
```

It is built from eight labelled native theorems:

- bit lengths 397 and 398 whole;
- bit length 399 as four chunks of its 360-node depth-12 frontier (`[0,90)`, `[90,180)`, `[180,270)`, `[270,end)`);
- bit length 400 as two chunks of its 166-node frontier (`[0,83)`, `[83,end)`).

These are glued by `chunkClear_compose` and `chunkClear_sound`. The whole module takes 119 s; the largest chunk takes
about 30 s on 32 threads.

## Axiom output

```
'TriPal.Tables.visitFast_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.chunkClear_compose' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.chunkClear_sound' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.bitLengthClear399' depends on axioms: [propext, Classical.choice, Quot.sound,
 TriPal.hex100Bits399Chunk0._native.native_decide.ax_1_1, ... Chunk1 ..., ... Chunk2 ..., ... Chunk3 ...]
'TriPal.noTriPalindromeHex100' depends on axioms: [propext, Classical.choice, Quot.sound,
 hex100Bits397, hex100Bits398, hex100Bits399Chunk0..3, hex100Bits400Chunk0..1 (each ._native.native_decide.ax_1_1)]
```

The milestone 1 and 2 axiom lines are unchanged.

## Counts against the completion records

`lake exe bench chunks B PLANS 12 SIZE 16` under WSL. For each bit length below, the nodes above the frontier plus
the nodes in the chunks equal the record's total (records summed over two shards, cut 12):

| Bit length | Nodes | Prunes | Breakdown |
|---|---:|---:|---|
| 397 | 7 | 4 | |
| 398 | 5 | 3 | |
| 399 | 238,994,566 | 179,245,925 | 2,294 nodes above the frontier + 238,992,272 in chunks |
| 400 | 72,306,062 | 54,229,547 | 826 above + 72,305,236 in chunks |

The fast step also reproduces the C reference counts on hex 80 (bits 317 to 320, 16,798,734 nodes), and on the
133-subtree sample (21,224,972 nodes and 15,918,862 prunes, identical before and after).

## Throughput at bit length 472, same 133-subtree sample, WSL

Measured with `lake exe bench sample 472 PLANS_118 20 1500 [24]` (every 1500th of the 199,011 depth-20 nodes). The
before and after runs were back to back under the same load; timings are rough.

| Checker | 1 thread | 32 threads (tasks below depth 24) |
|---|---:|---:|
| milestone 2 (`visit`) | 143,720 nodes/s | 1,591,196 nodes/s |
| milestone 3 (`visitFast`) | 154,442 nodes/s | 1,938,884 nodes/s |

That is +7% on one thread and +22% on 32 threads. In milestone 2 I measured 153,577 and 2,093,811 on a quieter box,
so load varies the figures by about 20%.

A `perf` profile of the fast checker on a smaller sample attributes about half the samples to allocation and copying
of GMP objects:

- `free` 10.7%, `malloc` 8.8%, `realloc` 5.2%, `mi_free` 2.2%;
- `__gmpz_init_set` 7.7% and `__gmpn_copyi` 5.8%;
- `__gmp_default_allocate` 5.0%, `__gmpz_realloc` 2.8%, `__gmpz_clear` 2.1%.

The arithmetic itself (`mpz_add`, `tdiv_q`, `tdiv_r`, `mul`) is about 12%. The work statistics show no window-loop
problem: 2.4 windows are evaluated per Rule 2 child, and no prefix is ever rebuilt from scratch. Lean's `Nat` makes a
fresh GMP object for every operation, so only fixed-width arithmetic avoids that cost. I did not attempt fixed-width
arithmetic in this milestone.

## Projection for hex 118 to 126 (600,008,478,006 nodes, from the C records)

At the milestone 3 rates on bit length 472:

- one thread: **1,079 thread-hours**;
- 32 threads: **86.0 wall hours** (75 to 80 h at the quieter milestone 2 parallel rate).
- Chunks: at 1.94e6 nodes/s, a chunk with a 15-minute target holds 1.75e9 nodes, which gives **about 344 chunks**
  (258 if chunks run to the 20-minute cap with no margin). Chunks are frontier slices per bit length, so each of the
  36 bit lengths gets its own slice sizes. A generator should size them from `bench chunks` counts.
- Hex 118 to 128 (824e9 nodes): about 118 wall hours.

## Open `sorry`s

None.

## Concerns

- **Speed.** The per-node gain is small. The next real lever is a proved fixed-width residue type for the Rule 2
  window arithmetic and the decimal prefix (UInt64 limbs, Montgomery or Barrett). The profile says that would cut
  about half of the time; it is a substantial proof.
- **Hex 118 to 126 replay.** 344 chunk theorems in one Lean project means about 86 h of `lake build` across many
  modules. A restart re-runs only the modules that did not finish, because Lake caches finished modules. The modules
  must be generated, and the frontier depth chosen per bit length so that no single subtree exceeds a chunk's budget.
- **Windows and Linux.** The Windows build cannot do hex 100 (its native runtime is about 5 times slower). The Linux
  checkout must be pulled from the main repository after each commit.
- **Timing noise.** Timings vary about 20% with CI load.
- **Things installed in WSL.** `perf` (via `linux-tools-generic` and `linux-perf`), plus `~/lean-proof`, `~/plans`
  (plan copies), the milestone 2 bench copy in `~/tripal-bench`, and `~/.elan`.
