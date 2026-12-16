# Lean proof, milestone 5 report

Status: DONE. The hot loop now runs on a proved fixed-width limb layer with no GMP numbers on the common path. The
refinement proof is complete: `LimbTables.visitEntry_eq` shows the limb search returns exactly the hits, nodes and
prunes of the milestone 4 step (`visitFast`) for every node whose depth leaves room for the remaining levels. There
is no `sorry` anywhere. At bit length 472 the sample runs 2.9 times faster on one thread and 5.4 times faster on 32
threads. Hex 100 and hex 104 were rebuilt with the new step, and their counts are unchanged.

Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof` (local only, not
pushed).

- `6ca2e23`: the limb layer, the limb search, and the proofs.
- The milestone 5 commit that adds this file: the README and this report.

Every long command ran under its own `timeout` of at most 1100 s, one chunk module per command.

## Versions and builds

- Toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0`, both unchanged.
- **Windows:** `lake build` passes (this now includes the hex 24, 64 and 80 native theorems on the limb step). The
  axiom report has no `sorryAx`.
- **WSL (`~/lean-proof`, at `6ca2e23`):** the default build took 100 s, `TriPalHex100` 36 s (120 s before), and
  `TriPalHex104` was built one module per command (timings below). Neither axiom report has a `sorryAx`. Other CI
  jobs were running throughout (load average 6 to 40).

## 1. The fixed-width layer

### Choice of representation

The profile drove the choice. A micro-benchmark in compiled Lean (WSL) adding two 480-bit values gave:

| Form | ns per add |
|---|---:|
| `Nat` (GMP) | 44 to 78 |
| `Array Nat` of 30-bit limbs, push loop | 52 to 97 |
| `List Nat` of 57-bit limbs | 62 |
| structure with ten scalar `Nat` fields, straight-line code | 8 to 14 |

Limbs are therefore a ten-field structure `L10` (`TriPalChecker/Limbs.lean`). Each field is a `Nat` below `2^63`,
which Lean keeps unboxed, so one operation is a single small-object allocation and never touches GMP. I did not
use `UInt64`: Lean has no 64x64 to 128-bit multiply, and its bitvector proofs would be heavier than proofs about
`Nat`. The base is a parameter, and three bases are used:

- **decimal, `10^18`:** the node value, exact below `10^180` (the value is below `2^513`). The prefix exponent and
  the new prefix digits are read straight off the limbs;
- **binary, `2^57`:** the residue of `R - V` modulo `2^570`, where `R` is the reversed decimal prefix and `V` the
  node value. Rule 1 asks whether this residue vanishes modulo `2^m`, `m <= 256`;
- **quinary, `5^12`:** the residue of `R - V` modulo `5^120`. Every Rule 2 modulus `5^K` divides `5^120`, so the
  reduction modulo `5^K` is a truncation and `lambda * start mod 5^K` is a truncated limb product. No division is
  needed.

A node no longer carries `R`. It carries the exponent, the digit count and the two residues. A child adds table
entries to all three: `digit * pairWeight` to the value, its negation to the residues, and `d * 10^j` to the
residues for each new prefix digit `d`. Leaves, prefixes rebuilt from scratch and table misses fall back to `Nat`;
none occur in the 472 sample.

The limb search runs only when `LimbTables.ok` holds: at most 512 bits and every plan exponent at most 110 (the
largest plan exponent on disk is 52). Otherwise `visitEntry` falls back to `visitFast`. Window bounds are clamped
to the modulus; a window whose bound is at least the modulus never fires, clamped or not.

### Thread scaling

The first limb version reached 2.25M nodes/s on one thread but only 4.0M on 32. A `perf` profile at 32 threads
showed atomic reference counting on objects shared across tasks:

- `List.take`/`zip` of the window list per child, 40%;
- `lean_dec_ref_cold` and `lean_del_core`, 31%.

Fixes, each measured:

- per-certificate fast and slow window lists, and per-node (window, value) pairs: 9.1M;
- tables as scalar columns, read into a fresh `L10`. One field was added so that the compiler's cell reuse could
  not take ownership of the shared table: 9.8M;
- a closure-free child loop (`visitDigits`) over a scalar viability table: 18M.

### The proof (no `sorry`, 1484 lines)

- `TriPalProofs/LimbFacts.lean`: each straight-line operation equals a list function by unfolding, and the list
  function is proved by induction. Results: `toNat_add` (addition modulo `base^10`), `toNat_mul` (via an explicit
  degree-18 identity), `toNat_truncate`, `isZero_eq`, `lt_eq`, `quotientEq_eq`, `ofNat`, `get`. Each also keeps the
  limbs normalized.
- `TriPalProofs/LimbRule2.lean`: table lookups (`step_eq`, `negStep2_eq`, `certAt_eq`, `isViable_eq`, and so on).
  `windowFiresLimbs_eq` reduces to the milestone 4 `windowFiresFast_correct`. `rule2Limbs_eq` shows that Rule 2
  on the quinary residue equals `rule2Fast` on the `Nat` base.
- `TriPalProofs/LimbPrefix.lean`: `commonExponent_eq` (the exponent search on decimal limbs), `digitAt_eq`, and
  `extend_spec` (the residues follow `R + 10^length * rev(new digits)`). Together these give `childPrefix_rel`.
- `TriPalProofs/LimbEquality.lean`:
  - `rule1Prunes_eq`;
  - `NodeRel` and `OutRel`, and `childOutcome_rel`: the limb child step relates to `childOutcomeFast` in every
    case, including leaves;
  - `visit_eq` (induction over the closure-free loop), `visitEntry_eq`, `visitParallel_get` and
    `searchParallel_eq`.

`ChunkSound` and `SearchSound` now go through `LimbTables.visitParallel_get`. All new theorems depend only on
`[propext, Classical.choice, Quot.sound]`.

The residue invariant is stated in `ZMod`: `(residue : ZMod 2^570) = R - V`. This makes the update steps ring
identities. Rule 1 and Rule 2 map it down with `ZMod.castHom`.

## 2. Throughput at bit length 472

Same 133-subtree sample as milestones 2 to 4 (`bench sample 472 PLANS_118 20 1500 [24]`): every run gave 21,224,972
nodes, 15,918,862 prunes and no hits. "Before" is the saved milestone 4 binary (`~/bench-m4/bench`, built from
`4b784b4`); "after" is `6ca2e23`. Pairs ran back to back.

| Round (load average) | 1 thread before | 1 thread after | 32 threads before | 32 threads after |
|---|---:|---:|---:|---:|
| 1 (about 6) | 708,774 | 2,070,526 | 3,189,806 | 17,158,425 |
| 2 (about 6, rising) | 727,929 | 1,260,465 | 3,217,855 | 18,667,521 |

Round 1 gives 2.9 times on one thread and 5.4 times on 32 threads. The one-thread "after" figure moves most with
load: 1.2M to 2.1M across committed runs, and 2.25M to 2.37M in quieter earlier runs of pre-commit builds. The
milestone 4 binary gave 875,076 on one thread and 3,465,301 on 32 threads in a quieter earlier run. At 32 threads
the committed build gave 17.2M to 19.1M, and once 10.3M at load average 10.

Split depth with 32 threads, after: 21 gives 18.4M, 24 gives 19.1M, 28 gives 3.4M and 32 gives 0.38M. Levels
between the sampled depth and the split run serially on `Nat`, as in milestone 4.

Other count checks with the new step:

- bits 5 to 176 without plans: per-bit-length nodes and prunes identical to the milestone 4 binary (172 lines,
  `cmp` equal);
- hex 80 (317 to 320): 16,798,734 nodes, as in the C reference;
- hex 100 bits 399 and 400: 238,994,566 / 179,245,925 and 72,306,062 / 54,229,547, as in the records;
- hex 104 bit 415: below.

## 3. Hex 100 and hex 104 rebuilt (WSL)

The theorems and their statements are unchanged; they now evaluate the limb step:

- `TriPalHex100` (eight chunk theorems): 33 s for the module, 36 s with Lake (120 s in milestone 3);
- `TriPalHex104`, one module per command:

| Module | Milestone 4 | Milestone 5 |
|---|---:|---:|
| bits 413, 414, 416 | | 3.5 s, 2.8 s, 2.4 s |
| bit 415 chunk 0 | 277 s | 112 s |
| bit 415 chunk 1 | 243 s | 101 s |
| bit 415 chunk 2 | 272 s | 106 s |
| `TriPalHex104` | 2.7 s | 3.0 s |

`bench chunks 415 PLANS_104 9 104 24` gives the same per-chunk counts as milestone 4 and a total of
**2,628,124,094 nodes and 1,971,093,071 prunes**, equal to the C reference. The chunks ran in 77, 79 and 76 s,
which is 11.4M nodes/s (3.1M in milestone 4, so 3.7 times faster). On a chunk-sized sample of bit length 415 under
heavy load (load average 27 to 42), split 16 gave 17.1M against 12.0M for split 24, because the levels from the
frontier depth (9) to the split run serially.

## Axiom output

```
'TriPal.L10.toNat_add' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.L10.toNat_mul' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.rule2Limbs_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.LimbTables.childPrefix_rel' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.LimbTables.visit_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.LimbTables.visitEntry_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.LimbTables.visitParallel_get' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.searchParallel_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
```

Theorems B to E keep their single `..._native.native_decide.ax_1_1` per native theorem, and there is no `sorryAx` in
`AxiomReport.lean`, `AxiomReportHex100.lean` or `AxiomReportHex104.lean`. `native_decide` still appears only in the
labelled theorems: `git grep "by native_decide"` lists the same 18 theorems plus one doc comment.

## Theorems (no `sorry`)

| Theorem | Range | Notes |
|---|---|---|
| A | `16 ≤ n < 2^16` | |
| B | `16 ≤ n < 2^176` | |
| C | `[2^92, 2^96)`, `[2^252, 2^256)`, `[2^316, 2^320)` | now on the limb step |
| D | `[2^396, 2^400)` | Linux build, now on the limb step |
| E | `[2^412, 2^416)` | Linux build, now on the limb step |

## 4. Projection for hex 118 to 126 (600,008,478,006 nodes)

Per-hex-length counts come from docs/RESULTS.md. Each hex length's nodes sit almost entirely in one bit length, as
at hex 104.

| Rate used | Thread-hours (1 thread) | Wall hours (32 threads) | Chunks at a 300 s target |
|---|---:|---:|---:|
| milestone 4, measured today (0.71M / 3.19M) | 235 | 52 | about 630 + 27 small |
| this milestone, 472 sample (2.07M / 17.2M) | **80** | **9.7** | **about 122 + 27 small** (5.2e9 nodes each) |
| this milestone, hex 104 chunk rate (11.35M) | | 14.7 | about 180 + 27 small |

"27 small" counts the three nearly empty bit lengths of each hex length, one module each. Hex 118 to 128 (824e9
nodes) would take about 13.3 wall hours at 17.2M.

## Concerns

- **Split depth for chunk theorems.** Levels between the frontier depth and the split depth run serially on `Nat`
  in the main thread. For hex 118 and up, generate with a split near the frontier depth plus 7 (16 for a depth-9
  frontier), or make the levels above the split spawn tasks too. I did not change the generator's default (24); the
  hex 104 modules keep split 24. The generator's default `--rate 3e6` is now conservative: it gives about 3 to 6
  times more chunks than needed.
- **Load.** All timings were taken with CI containers on the box (load average 6 to 40). One-thread figures moved
  by a factor of about 1.9 between runs.
- **Remaining cost.** The 32-thread profile still shows some shared-object traffic: `certAt` per node, the
  window objects in the per-node pairs, and `tables.candidates` above the split. These are now per node, not per
  child.
- **Scope of the fast path.** The fast path is limited to at most 512 bits and plan exponents at most 110. Beyond
  that the search falls back to `visitFast`, which is correct but slow.
- **Not committed:** temporary scripts under `.claude/scripts/` (deleted at the end) and scratch builds under
  `~/scratch` in WSL (`m5bench`, `limbspike`, `m5counts`, perf data). `~/bench-m4` holds the
  saved milestone 4 binary.
