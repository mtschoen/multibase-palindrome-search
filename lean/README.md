# Lean 4 proof: no palindrome in bases 2, 10 and 16 in a range

Milestones 1 to 3 of a formal proof. Everything here is about this specification (`TriPalProofs/Spec.lean`):

```lean
def IsBasePalindrome (b n : ℕ) : Prop := Nat.digits b n = (Nat.digits b n).reverse
```

`Nat.digits` is Mathlib's little-endian digit list without leading zeros.

## What is proved

Every theorem below states `¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)` for the
range shown.

| Theorem | Range | How |
|---|---|---|
| `TriPal.noTriPalindromeKernel` (A) | `16 ≤ n < 2^16` | brute-force scan proved sound, evaluated by the kernel (`decide +kernel`) |
| `TriPal.noTriPalindrome` (B) | `16 ≤ n < 2^176` | checker version 1 (Rule 1), one `native_decide` |
| `TriPal.noTriPalindromeHex24` (C) | `2^92 ≤ n < 2^96` | checker version 2 with Rule 2 and plans, one `native_decide` |
| `TriPal.noTriPalindromeHex64` (C) | `2^252 ≤ n < 2^256` | same |
| `TriPal.noTriPalindromeHex80` (C) | `2^316 ≤ n < 2^320` | same |
| `TriPal.noTriPalindromeHex100` (D) | `2^396 ≤ n < 2^400` | version 2 in proved frontier chunks: eight `native_decide` chunk theorems glued by `chunkClear_compose`; built under Linux only (`TriPalHex100.lean`) |

Supporting theorems, all kernel-checked with no computation: `searchBitLength_complete` (version 1) and
`searchParallel_complete` (version 2, for any plan and any split depth): every positive tri-palindrome `n` is among
the hits at bit length `(Nat.digits 2 n).length`; `searchParallel_eq`: the task-parallel search returns the serial
result. Positive controls (`decide +kernel`): both checkers and the scan report 1, 3, 5, 7 and 9.

Below 16 the tri-palindromes are 0 (empty digit list), 1, 3, 5, 7 and 9, which is why ranges start at 16.

### Checker version 1 (`TriPalChecker/Tree.lean`, milestone 1)

For each bit length `B` it searches hex palindromes from the outside in, one hex digit per level (the digit and its
mirror copy). A child digit is examined only if the bits of its high copy are padding and zero, or equal their
binary mirror (which lies in the new digit or the previous one), and at depth 0 only if the top bit is set. Non-leaf
children are discarded by Rule 1 of docs/VERIFICATION.md (2-adic test on the shared decimal prefix of the child's
interval); leaves by the full palindrome test (Rule 4).

The soundness proof (`TriPalProofs/TreeSound.lean`) follows the path of a tri-palindrome `n` through the tree: the
node at depth `k` is `(n % 16^k, n / 16^(L-k))`, the filters are necessary conditions that `n` satisfies, and the
leaf is `n` itself. The only structural fact it needs is that every hex digit of a binary and hex palindrome is below
`2^(4 - padding)` (`Candidate.hexDigit_lt`), which bounds the node interval.

### Checker version 2 (`TriPalChecker/Search.lean`, milestone 2)

The same tree, with:

- per-bit-length tables (powers of 16, 10 and 2, middle widths, their digit counts, viable digits per depth and
  previous digit);
- the reversed decimal prefix carried from parent to child: `rev(q) = rev(q') + 10^p' * rev_j(q mod 10^j)` where
  `q / 10^j = q'`, so only the child's new digits are reversed (`reversed_extend`);
- Rule 2 (the 5^K window certificate). A plan gives, per node depth, an exponent `K` and multipliers `lambda`. The
  checker builds the orbit masks of the deeper levels itself and computes each window's shift and bound from them
  (`windowStats`); the plan's own `negabs` and `span` are not read. The proof shows the deep part of `n` is a subset
  sum of those masks (`Candidate.deep_subsetSum`) and that any window computed this way bounds every subset sum
  (`windowStats_bound`), so any plan, right or wrong, is sound; a wrong plan only loses pruning;
- a fast child step (milestone 3, `visitFast`, proved equal to `visit` in `TriPalProofs/FastEquality.lean`): node
  value and Rule 2 base once per node, per-digit Rule 2 terms from a table, so a child discarded by Rule 2 never builds
  its full value, and the exponent search returns its quotient;
- frontier chunks (`chunkClear`): the subtrees of a slice of one bit length's depth-`d` frontier.
  `chunkClear_compose` glues adjacent slices and `chunkClear_sound` turns the whole frontier into `BitLengthClear`
  (`TriPalProofs/ChunkSound.lean`), so one bit length can be split into several `native_decide` theorems that each
  fit a time limit;
- `searchParallel`: subtrees below a split depth run as `Task`s; `Task.spawn`, `Task.map` and `Task.bind` are
  defined as their pure results, so `searchParallel_eq` is a plain proof.

Its node and prune counts equal the C reference (`bin/tripal_dual_cpu --cut 0`) on every bit length checked (see
the milestone 2 report), and without plans they equal version 1.

## Trusted base

- The statement: `IsBasePalindrome` above and the theorem statements in `TriPalProofs/KernelTheorem.lean`,
  `TriPalProofs/NativeTheorem.lean` and `TriPalProofs/Rule2Theorems.lean`.
- Lean's kernel and the axioms `propext`, `Classical.choice`, `Quot.sound`.
- For Theorems B and C only: one axiom per native theorem, created by `native_decide`, of the form
  `TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1 : decide (TriPal.noHitsInBitLengths 5 172 = true) = true`.
  Trusting it means trusting the Lean compiler, the C toolchain, the runtime (including its task scheduler for
  version 2) and big-number arithmetic, and the hardware for the run. Theorem A, the soundness theorems and the
  controls do not depend on any of them.

Not trusted: the C and CUDA search code, the Python scripts, the plan files (`TriPalChecker/PlanData.lean`),
docs/VERIFICATION.md.

`native_decide` appears only in `TriPalProofs/NativeTheorem.lean` (`noHitsBelow2Pow176`),
`TriPalProofs/Rule2Theorems.lean` (`noHitsHex24`, `noHitsHex64`, `noHitsHex80`) and `TriPalHex100.lean` (the eight
`hex100...` theorems), each a separately labelled theorem.

## Layout

- `TriPalChecker/` (library `TriPalChecker`, core Lean only, `precompileModules = true`): the executable checkers
  (`Scan`, `Tree` = version 1, `Search` = version 2) and the generated `PlanData`.
- `TriPalProofs/` (library `TriPalProofs`, Mathlib): specification, bridges to `Nat.digits`, soundness, theorems.
- `Bench.lean` (`lake exe bench MODE ...`, modes documented in the file): version 1, version 2 serial or parallel,
  and bounded subtree samples of one bit length.
- `AxiomReport.lean`: `#print axioms` for the theorems above; `AxiomReportHex100.lean` for Theorem D (Linux build).
- `TriPalHex100.lean` (library `TriPalHex100`, not a default target): the hex 100 chunk theorems.
- `notes/`: design consultations, briefs and milestone reports.
- `cross_check_counts.py`: node counts of the Rule 1 tree from the repository's Python orbit construction.
- `generate_plan_data.py`: writes `TriPalChecker/PlanData.lean` from plan files, recording their SHA-256.

## Build and check

Two supported builds of the same sources:

- **Windows (native)**, small theorems: from `lean/` in PowerShell, `lake exe cache get`, then `lake build` (about
  2.5 minutes) and `lake env lean AxiomReport.lean`.
- **Linux (WSL Ubuntu-24.04)**, everything including hex 100: the checkout lives in the WSL home directory,
  `~/lean-proof` (a clone of this repository's `lean-proof` branch; building on `/mnt/c` is slower), with elan in
  `~/.elan`. One command from Windows after committing:
  `wsl -d Ubuntu-24.04 -- bash -lc "cd ~/lean-proof && git pull -q && cd lean && lake exe cache get && timeout 1150 lake build && timeout 1150 lake build TriPalHex100 && lake env lean AxiomReportHex100.lean"`.
  On this machine the default build takes about 65 s and `TriPalHex100` about 120 s.

Big-number arithmetic is about 5 times faster under Linux than in the native Windows runtime, so the large
computations belong there.

Toolchain `leanprover/lean4:v4.37.0`, Mathlib `v4.37.0` (pinned in `lean-toolchain`, `lakefile.toml` and
`lake-manifest.json`). From this directory, in PowerShell or a POSIX shell:

```
lake exe cache get            # Mathlib build cache; never build Mathlib from source
lake build                    # checkers, bench, all proofs (a few minutes; the native theorems run in parallel
                              # where they can)
lake env lean AxiomReport.lean
```

Expected axiom output: the soundness theorems, `searchParallel_eq`, `noTriPalindromeKernel` and the controls depend
on `[propext, Classical.choice, Quot.sound]` at most; each of `noTriPalindrome`, `noTriPalindromeHex24`,
`noTriPalindromeHex64` and `noTriPalindromeHex80` additionally on exactly one `..._native.native_decide.ax_1_1`.
Any `sorryAx` is a failure.

Confinement check: `git grep -n "by native_decide" -- 'lean/*.lean'` must list only the twelve theorems named above.

Count cross-checks (`bin/` is the repository's ignored output directory; `PLANS` is a plan directory such as
`bin/dual_lattice/parity_plans/80-80` of a checkout that has run the plan dumps):

```
cd lean && lake exe bench v1 1 176 > ../bin/lean-v1.out && cd ..
python -B lean/cross_check_counts.py 1 176 > bin/python-counts.out          # same per-bit-length counts
cd lean && lake exe bench serial 317 320 PLANS > ../bin/lean-v2.out && cd ..
bin/tripal_dual_cpu 80 80 --plan-dir PLANS --cut 0                          # same nodes and prunes
```

Regenerate the plan data with
`python -B generate_plan_data.py planHex24=PLANS_20_24:93-96 planHex64=PLANS_64:253-256 planHex80=PLANS_80:317-320`.

Throughput (`lake exe bench sample ...`) is much higher under Linux (WSL) than natively on Windows, because big-number
allocation dominates; see the milestone 2 report.
