# Lean 4 proof: no palindrome in bases 2, 10 and 16 in a range

Milestone 1 of a formal proof. Everything here is about this specification (`TriPalProofs/Spec.lean`):

```lean
def IsBasePalindrome (b n : ℕ) : Prop := Nat.digits b n = (Nat.digits b n).reverse
```

`Nat.digits` is Mathlib's little-endian digit list without leading zeros.

## What is proved

| Theorem | Statement | How |
|---|---|---|
| `TriPal.noTriPalindromeKernel` (Theorem A) | `16 ≤ n → n < 2^16 → ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)` | brute-force scan proved sound, evaluated by the kernel (`decide +kernel`) |
| `TriPal.noTriPalindrome` (Theorem B) | the same for `16 ≤ n < 2^176` | pruned tree search proved sound; the one Boolean computation is `native_decide` |
| `TriPal.searchBitLength_complete` | every positive tri-palindrome `n` is in `(searchBitLength (Nat.digits 2 n).length).hits` | kernel-checked proof, no computation |
| `TriPal.treeReportsSmallHits`, `TriPal.smallTriPalindromesDetected`, `TriPal.scanBlockReports9` | positive controls: both checkers report 1, 3, 5, 7 and 9 | `decide +kernel` |

Below 16 the tri-palindromes are 0 (empty digit list), 1, 3, 5, 7 and 9, which is why both ranges start at 16.

### Theorem B's checker (`TriPalChecker/Tree.lean`)

For each bit length `B` it searches hex palindromes from the outside in, one hex digit per level (the digit and its
mirror copy). A child digit is examined only if the bits of its high copy are padding and zero, or equal their
binary mirror (which lies in the new digit or the previous one), and at depth 0 only if the top bit is set. Non-leaf
children are discarded by Rule 1 of docs/VERIFICATION.md (2-adic test on the shared decimal prefix of the child's
interval); leaves by the full palindrome test (Rule 4). There is no Rule 2 (dual lattice) and no Rule 3 (mod 11).

The soundness proof (`TriPalProofs/TreeSound.lean`) follows the path of a tri-palindrome `n` through the tree: the
node at depth `k` is `(n % 16^k, n / 16^(L-k))`, the viability filter and Rule 1 are necessary conditions that `n`
satisfies, and the leaf is `n` itself. The only structural fact it needs is that every hex digit of a binary and hex
palindrome is below `2^(4 - padding)` (`Candidate.hexDigit_lt`), which bounds the node interval. The checker's own
choices (exponent search start and fuel, digit list fuel, the leaf pre-filter) are verified at run time or proved
harmless; none of them is trusted.

## Trusted base

- The statement: `IsBasePalindrome` above and the theorem statements in `TriPalProofs/KernelTheorem.lean` and
  `TriPalProofs/NativeTheorem.lean`.
- Lean's kernel and the axioms `propext`, `Classical.choice`, `Quot.sound`.
- For Theorem B only: the axiom `TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1 :
  decide (TriPal.noHitsInBitLengths 5 172 = true) = true`, created by `native_decide`. Trusting it means trusting
  the Lean compiler, the C toolchain, the runtime and GMP arithmetic, and the hardware for the 90 seconds of the
  run. Theorem A, the soundness theorems and the controls do not depend on it.

Not trusted: the C and CUDA search code, the Python scripts, plan files, docs/VERIFICATION.md.

`native_decide` appears in exactly one theorem, `TriPal.noHitsBelow2Pow176` in `TriPalProofs/NativeTheorem.lean`.

## Layout

- `TriPalChecker/` (library `TriPalChecker`, core Lean only, `precompileModules = true`): the executable checkers.
- `TriPalProofs/` (library `TriPalProofs`, Mathlib): specification, bridges to `Nat.digits`, soundness, theorems.
- `Bench.lean` (`lake exe bench FIRST LAST`): runs the Theorem B checker compiled on one thread, prints per bit
  length nodes and hits, then total nodes, elapsed time and nodes per second.
- `AxiomReport.lean`: `#print axioms` for the theorems above.
- `cross_check_counts.py`: node counts of the same tree from the repository's Python orbit construction.

## Build and check

Toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0` (pinned in `lean-toolchain`, `lakefile.toml` and
`lake-manifest.json`). From this directory, in PowerShell or a POSIX shell:

```
lake exe cache get            # Mathlib build cache; never build Mathlib from source
lake build                    # checkers, bench, all proofs (about 2 minutes: Theorem A's kernel scan about
                              # 1 minute, Theorem B's native run about 1.5 minutes)
lake env lean AxiomReport.lean
```

Expected axiom output: `noTriPalindromeKernel`, `searchBitLength_complete` and `noHitsInBitLengths_sound` depend
on `[propext, Classical.choice, Quot.sound]` only; `noTriPalindrome` additionally on
`TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1`. Any `sorryAx` is a failure.

Confinement check: `git grep -n "by native_decide" -- 'lean/*.lean'` must list only `TriPalProofs/NativeTheorem.lean`.

Node count cross-check (from the repository root; both print `bits B nodes N hits [...]` lines):

```
cd lean && lake exe bench 1 176 > ../bin/lean-bench.out && cd ..
python -B lean/cross_check_counts.py 1 176 > bin/python-counts.out
```

For bits 1 to 176 the per-bit-length node counts and hits agree (11,665,080 nodes in total; hits only at bits 1 to
4: 1, 3, 5, 7, 9).
