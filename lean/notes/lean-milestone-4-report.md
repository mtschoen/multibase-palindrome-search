# Lean proof, milestone 4 report

Status: DONE, with a shortfall on item 1. I did not build a fixed-width (limb) arithmetic layer. Instead the hot loop
was restructured, and the restructure is proved equal to the version 2 step. The result is 5.4x faster on one
thread and 1.5x faster on 32 threads at bit length 472. Big-number allocation still dominates the profile; what a
limb layer would still need is listed under "Remaining for a limb layer".

Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof` (local only, not
pushed).

- `30a842b`: the proved speed step.
- The milestone 4 commit that adds this file: the generator, hex 104 and the docs.

Every long command ran under its own `timeout` of at most 1100 s.

## Versions and builds

- Toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0`. `TriPalProofs/FastEquality.lean` now imports
  `Mathlib.Data.ZMod.Basic`.
- **Windows:** `lake build` passes and the axiom report has no `sorryAx`.
- **WSL (`~/lean-proof`):** the default build plus `TriPalHex100` and `TriPalHex104`.

## 1. Hot-loop speed, proved equal to version 2

What changed (`TriPalChecker/Search.lean`):

- **Rule 2 by comparisons.** Each node precomputes `(lambda * start + shift) mod Q` for its first four windows.
  Each window carries a 16-entry table per child digit holding `term = lambda * (digit * pairWeight mod Q) mod Q`,
  `high = bound + term`, `wraps = high < Q` and `low = high - Q`. Testing a child against one of those windows is then
  two comparisons with no arithmetic (`windowFiresFast`). Windows after the fourth use the old formula.
- **Lazy full prefix rebuild.** In `childPrefixFast` the full rebuild of the decimal prefix (digit count plus
  reversal of the whole quotient) was a `let` before the `match`. The compiled code evaluated it eagerly, so every
  surviving child reversed its entire decimal quotient digit by digit: about two big-number allocations per digit,
  over 100 digits. It is now `fullPrefix`, called only in the branches that use it. This was the main cost. The
  profile pointed to it: `countDigits` and `revLoop` were running although no prefix is ever rebuilt on this sample.

Proofs (`TriPalProofs/FastEquality.lean`, no `sorry`):

- `window_residue`, a modular identity proved through `ZMod`;
- `windowFiresFast_correct`, which shows the comparison test equals `bound < (lambda * target + shift) mod Q`;
- `rule2Fast_some`, which shows the table-driven Rule 2 equals testing every window on the target;
- `Tables.visitFast_eq` still holds, so the step returns the same hits, nodes and prunes as the version 2 `visit`
  for every node whose depth leaves room for the remaining levels. There is no restriction on bit length.

Measured under WSL on the same 133-subtree sample at bit length 472 (21,224,972 nodes, 15,918,862 prunes, identical in
every run), with `lake exe bench sample 472 PLANS_118 20 1500 [24]`. Before is the saved milestone 3 binary, after is
this commit; each pair ran back to back:

| | 1 thread | 32 threads (split depth 24) |
|---|---:|---:|
| before (milestone 3) | 146,256 nodes/s | 2,344,005 nodes/s |
| after | 786,488 nodes/s | 3,529,260 nodes/s |

A rerun of the 32-thread figure gave 3,662,635 nodes/s. With split depths 21, 24, 28 and 32 it gave 3.60M, 3.66M,
3.43M and 0.40M. The comparison tables alone, measured before the prefix fix, made no measurable difference
(146k to 159k on one thread; the 32-thread pair moved within noise). The prefix fix was the gain.

Scaling on 32 threads is now only 4.5x. After the fix the profile is still about 40% GMP allocation and copying
(`gmpn_copyi`, `gmpz_init_set`, `malloc`, `free`, `realloc`), and that is the likely limit on parallel scaling too
(allocator contention).

### Remaining for a limb layer (not done)

- A fixed-width residue type (for example four `UInt64` limbs below 2^256) with add, sub, compare and
  mul-mod-Q (Barrett or Montgomery), each proved against `Nat`.
- Fixed-width forms of the node value and the decimal prefix, which reach about 512 bits and 155 digits, or a
  proved incremental decimal representation as in the C code.
- A refinement proof that the limb step equals `childOutcomeFast`.

My estimate is several hundred lines of proof. Multi-limb multiplication is out of reach for `bv_decide`.

## 2. Chunk generator and hex 104

`lean/generate_chunks.py --hex H --plans DIR --counts FILE --bench BENCH [--rate 3e6] [--target 300] [--split 24]`:

- reads the plan files and records each one's SHA-256;
- takes expected node counts from `tripal_dual_cpu` output or completion records;
- for each bit length, splits the work into `ceil(nodes / rate / target)` chunks;
- picks the shallowest frontier depth with at least 64 nodes per chunk (`bench frontiers`, which stops as soon as one
  is large enough) and splits the frontier into equal index ranges;
- writes one module per native theorem (`TriPalHex<H>/...`), so Lake caches finished chunks and a stopped build
  resumes;
- writes the composing `TriPalHex<H>.lean`, with one kernel-checked `BitLengthClear` per bit length via
  `chunkClear_compose` and `chunkClear_sound`, plus the range theorem;
- adds a lakefile entry.

Hex 110 has no plans, so I used hex 104, the largest length with run plans below hex 116 (hex 116 projects past an
hour). Expected counts came from the C reference: `bin/tripal_dual_cpu 104 104 --plan-dir run_plans/104 --cut 0`,
which ran 13.5 min on one Windows thread. Bit 415 has 2,628,124,094 nodes; the other three bit lengths have 17, 3
and 18 nodes.

Generated layout:

- bits 413, 414 and 416 in one piece each;
- bit 415 in three chunks of its 310-node depth-9 frontier (`[0,104)`, `[104,208)`, `[208,end)`).

Under WSL, each chunk module built under its own `timeout 1100 lake build TriPalHex104.<module>`:

| Module | Build time |
|---|---:|
| chunk 0 | 277 s |
| chunk 1 | 243 s |
| chunk 2 | 272 s |
| `TriPalHex104` (the small bit lengths and the composition) | 2.7 s |

Total about 13.2 min. Theorem:

```lean
theorem noTriPalindromeHex104 (n : ℕ) (h1 : 2 ^ 412 ≤ n) (h2 : n < 2 ^ 416) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)
```

`lake exe bench chunks 415 PLANS_104 9 104 24` gives these counts:

| | Nodes | Prunes | Time |
|---|---:|---:|---:|
| above the frontier | 1,574 | 871 | |
| chunk 0 | 901,290,940 | 675,968,309 | 258 s |
| chunk 1 | 843,589,448 | 632,692,190 | 267 s |
| chunk 2 | 883,242,132 | 662,431,701 | 321 s |
| total | **2,628,124,094** | **1,971,093,071** | |

The totals equal the C reference exactly. The chunks were balanced within 7%, and each ran close to the 300 s
target.

## Axiom output

```
'TriPal.Tables.visitFast_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.bitLengthClear415' depends on axioms: [propext, Classical.choice, Quot.sound,
 TriPal.hex104Bits415Chunk0._native.native_decide.ax_1_1, ...Chunk1..., ...Chunk2...]
'TriPal.noTriPalindromeHex104' depends on axioms: [propext, Classical.choice, Quot.sound,
 hex104Bits413, hex104Bits414, hex104Bits415Chunk0..2, hex104Bits416 (each ._native.native_decide.ax_1_1)]
```

`AxiomReport.lean` (Windows) shows no `sorryAx`. Everything from milestones 1 to 3 is unchanged.

## Theorems (no `sorry`)

| Theorem | Range | Notes |
|---|---|---|
| A | `16 ≤ n < 2^16` | |
| B | `16 ≤ n < 2^176` | |
| C | `[2^92, 2^96)`, `[2^252, 2^256)`, `[2^316, 2^320)` | |
| D | `[2^396, 2^400)` | Linux build |
| E (new) | `[2^412, 2^416)` | Linux build |

## 3. Projection for hex 118 to 126 (600,008,478,006 nodes)

At the milestone 4 rates on bit length 472 under WSL:

- one thread: **212 thread-hours**;
- 32 threads at 3.53M nodes/s: **47 wall hours**;
- at the 300 s chunk target: **about 567 chunks** of about 1.06e9 nodes each, or about 189 chunks sized to
  15 minutes;
- hex 118 to 128 (824e9 nodes): about 65 wall hours.

The hex 104 run measured 3.1M nodes/s at bit length 415 (a different shape). Rates move about 20% with load.

## Concerns

- No limb layer yet (see the list above). Parallel scaling is only 4.5x, probably because of allocator contention
  in the remaining GMP traffic. A limb layer would address both.
- **Generator assumptions.** It sizes chunks by index range, assuming similar subtree sizes; the hex 104 chunks
  were within 7% of each other. It also needs expected node counts per bit length. Hex 118 to 128 have completion
  records; any other length needs a C reference run first.
- **Build parallelism.** Lake builds chunk modules in parallel, and each chunk already uses every thread. I built
  hex 104 one chunk module per command to stay under the 20-minute limit. A full replay should do the same (a
  driver that loops over modules, each under `timeout`).
- **Changes outside the repository:** `~/bench-m3` (saved milestone 3 binary) and `~/plans/104`. The counts file
  for hex 104 is a scratch file and is not committed; the counts are recorded above.
