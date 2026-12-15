# Lean proof, milestone 1 report

Status: DONE. Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof`
(local only, not pushed), base `8c3a04a` verified before starting. One commit: `0857234` "Add Lean 4 proof
milestone 1: no tri-palindrome in [16, 2^176)". The Lean project is under `lean/`, and `lean/.lake/` is in `.gitignore`.

## Versions

- Toolchain `leanprover/lean4:v4.37.0` (the elan default; `lean-toolchain`).
- Mathlib tag `v4.37.0` (commit `b19a33db3379b26e9dd8e640ee93c4f0548fca0a`), pinned in `lakefile.toml` and
  `lake-manifest.json`. `lake exe cache get` found every file already in the shared cache, so nothing was built from
  source.
- Layout: `TriPalChecker` is core Lean only (no Mathlib) with `precompileModules = true`. `TriPalProofs` uses Mathlib
  and holds the proofs. `bench` is a `lake exe`. Where the consultations disagreed I took the simpler option: `Nat`
  arithmetic (not limbs), one native theorem (no chunking or `Task`), no plan hints, and a fresh checker (Fable's
  framing).

## Theorems proved (no `sorry` anywhere)

Spec (`lean/TriPalProofs/Spec.lean`):

```lean
def IsBasePalindrome (b n : ℕ) : Prop := Nat.digits b n = (Nat.digits b n).reverse
```

Theorem A, kernel only (`lean/TriPalProofs/KernelTheorem.lean`):

```lean
theorem noTriPalindromeKernel (n : ℕ) (h1 : 16 ≤ n) (h2 : n < 2 ^ 16) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)
```

This is a brute-force scan with halving recursion (`scanBlock`, depth 16), proved sound by induction and evaluated by
`decide +kernel` in about 55 s. Kernel time scales linearly with the range, so 2^18 would take about 4 minutes; I kept
2^16 to keep `lake build` short. Positive controls are also proved by `decide +kernel`:
`isTriPalindrome 1, 3, 5, 7, 9 = true` and `scanBlock 8 3 = false` (the scan of `[8,16)` reports 9). There is also
`isTriPalindrome9 : IsTriPalindrome 9`.

Theorem B (`lean/TriPalProofs/NativeTheorem.lean`):

```lean
theorem noHitsBelow2Pow176 : noHitsInBitLengths 5 172 = true := by native_decide   -- the only native_decide

theorem noTriPalindrome (n : ℕ) (h1 : 16 ≤ n) (h2 : n < 2 ^ 176) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)
```

Supporting theorems (`lean/TriPalProofs/TreeSound.lean`), all kernel-checked:

```lean
theorem searchBitLength_complete {n : ℕ} (hpos : 0 < n) (h : IsTriPalindrome n) :
    n ∈ (searchBitLength (Nat.digits 2 n).length).hits
theorem noHitsInBitLengths_sound {first count : ℕ} (hfirst : 0 < first)
    (h : noHitsInBitLengths first count = true) (n : ℕ) (h1 : 2 ^ (first - 1) ≤ n)
    (h2 : n < 2 ^ (first + count - 1)) : ¬ IsTriPalindrome n
theorem treeReportsSmallHits :   -- by decide +kernel: positive control for the tree
    (searchBitLength 1).hits = [1] ∧ (searchBitLength 2).hits = [3] ∧ (searchBitLength 3).hits = [5, 7] ∧
      (searchBitLength 4).hits = [9]
```

How the checker works: it searches per bit length over hex digit pairs. A child digit is examined only if each bit of
its high copy is either zero padding or equal to its binary mirror (which lies in the new digit or the previous one).
At depth 0 the top bit must also be set. Non-leaf children go through Rule 1: the smallest `e` with
`lo/10^e = hi/10^e > 0` on the interval `[lo, lo + middleWidth]`, then the reversed prefix compared with the low bits
modulo `2^min(p, 4·fixed)`. Leaves go through a last-digit/leading-digit pre-filter and then the full palindrome test
(Rule 4).

The soundness proof does not formalize Lemma A's orbits. It follows the true `n` down the tree, where the node is
`(n % 16^k, n / 16^(L-k), previous digit)`, and shows that each filter is a necessary condition for `n`. The only
structural lemma is `Candidate.hexDigit_lt`: every hex digit of a binary and hex palindrome is below `2^(4-padding)`,
proved by induction down the high-bit chain. That lemma bounds the interval. Lemma D is `decimal_suffix`. The
exponent search start, its fuel, the digit-list fuel and the leaf pre-filter are all checked at run time or proved
harmless.

## Axiom output (`lake env lean AxiomReport.lean`)

```
'TriPal.noTriPalindromeKernel' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.treeReportsSmallHits' depends on axioms: [propext, Classical.choice]
'TriPal.searchBitLength_complete' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.noHitsInBitLengths_sound' depends on axioms: [propext, Classical.choice, Quot.sound]
'TriPal.noHitsBelow2Pow176' depends on axioms: [propext, Classical.choice,
 TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1]
'TriPal.noTriPalindrome' depends on axioms: [propext, Classical.choice, Quot.sound,
 TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1]
axiom TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1 : decide (TriPal.noHitsInBitLengths 5 172 = true) = true
```

In Lean 4.37 the native step shows up as a dedicated `_native...ax` axiom stating the evaluated Boolean equality. It
does not appear as `Lean.ofReduceBool`. `git grep -n "by native_decide" -- 'lean/*.lean'` lists only
`NativeTheorem.lean:14`.

## Throughput

I measured with `lake exe bench FIRST LAST`, which runs the Theorem B checker compiled on one thread. Each bit length
is timed with `IO.monoNanosNow` around the forced result, and the tool prints total nodes / elapsed. A node is an
examined (viable) child, including children pruned by Rule 1 and leaves. Run on 2026-12-15 on this machine, with
other jobs possibly sharing the CPU:

- Bits 129..176: **11,348,792 nodes in 83.5 s, 135,855 nodes/s** (the ≥1e7-node run).
- Bits 1..128: 316,288 nodes in 1.09 s, 291,241 nodes/s.
- Bits 1..176 run concurrently with the Python cross-check: 11,665,080 nodes in 96.3 s, 121,138 nodes/s.

The rate drops as numbers grow. Per-node cost is dominated by `Nat` bignum decimal work: the prefix exponent
search, the prefix digit list and its reversal. Optimizations already applied, none of which changed node counts:
`log2` fuel for digit lists, a closed-form middle width, a candidate filter on small digits only, and decimal-first
leaf tests with a last-digit pre-filter. Together they took bits 140..156 from 16k to 157k nodes/s.

`native_decide` ran compiled code. The `NativeTheorem` module takes 89 s in `lake build`, against 85 to 96 s for the
same bit lengths in the compiled bench, so the interpreter was not involved. `precompileModules` worked natively on
Windows.

## Count cross-checks

`python -B lean/cross_check_counts.py 1 176` (committed) rebuilds the Rule 1 + Rule 4 tree from the repository's
own `proof_checks.structure` orbits and `shared_prefix_code`, which is a transliteration of the C prefix routine. It
counts every examined child. Against `lake exe bench 1 176`, the per-bit-length node counts and hit lists are
**identical for all 176 bit lengths**: 11,665,080 nodes in total, with hits only at bits 1 to 4 (1, 3, 5, 7, 9).
That shows empirically that the hex-digit tree with the binary-mirror filter is exactly the orbit tree. This is not
proved, and it does not need to be.

The GPU and CPU completion records are not comparable. They use Rule 2 (dual-lattice windows), the mod 11 sieve and
the cut, so their trees differ from this one.

## Open `sorry`s

None. Every theorem named above is complete.

## Concerns

- Rule 1 alone scales badly. Nodes per bit length grow by about 2^(0.8·depth), and bit length 172 alone has 3.6e6
  nodes. Reaching hex 118 (B ≈ 469) needs Rule 2 plus parallel chunks.
- Throughput at full width will be lower than 136k/s, because decimal work grows with digit count. The Python
  reference running the same tree is faster at these sizes: about 300k nodes/s, using `str()` for the decimal
  conversion. Fable's stop threshold of 3e4 nodes/s is cleared by about 4x at B ≈ 170. At around 5e4/s the 6.0e11
  nodes for hex 118..126 would take about 140 core-days, so milestone 2 needs both an incremental reversed prefix and
  parallelism.
- Theorem A covers only 2^16 because kernel time grows linearly with the range (2^18 would take about 4 minutes).
- Mathlib v4.37 prints a "module system" warning for every non-module file that imports it. The warnings are noise
  and the build succeeds.
- One unrequested addition: `lean/cross_check_counts.py`, so that the count cross-check can be reproduced.
  Repository-level docs (README.md, docs/RESULTS.md, docs/VERIFICATION.md) are untouched.

## Recommended milestone 2

1. Make the decimal prefix incremental. Carry `rev_p(lo)` and `p` from parent to child, as the C code does, and
   prove the reuse condition (Claim C'). Measure nodes/s at B ≈ 470 on one full-width subtree before anything else.
2. Add Rule 2 (5^K windows) with the plans as untrusted hints. Check each window against the masks at run time, and
   prove the subset-sum window lemma over `Nat` using the centred-residue formulation in the Carbon/Astra
   consultations. Certify a mid length whose plan has levels, such as hex 100, then all four bit lengths of hex 119,
   with node counts compared to the completion records using the same cut and counter semantics.
3. Split the native computation into proved chunks (frontier at a cut depth, one `native_decide` per chunk glued by
   a lemma), or use `Task.spawn` with a proved serial equivalence. Re-time against the roughly 1e6 aggregate
   nodes/s needed for a one-week run of hex 118..126.
