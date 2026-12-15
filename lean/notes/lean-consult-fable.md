# Lean 4 nonexistence proof: consultation (Fable)

Read only; nothing was built or run. Lean is not installed on this machine (`lean`, `lake`, `elan` absent from
PATH), so every throughput figure below is an estimate to be replaced by the stage 0 measurement.

## 1. Soundness, feasibility, theorem, trusted base

Sound and feasible, with one change of framing: **the Lean checker should be a fresh, simpler algorithm that is
proved sound, not a formalization of the C port.** Lean only needs "every tri-palindrome survives the checker".
It does not need Lemma E, the frontier, resume, shards, Montgomery arithmetic or the orbit union-find, so
`docs/VERIFICATION.md` lines 571-668 and Gaps 1, 2, 3, 7 (lines 694-746) drop out of the trusted base instead of
being formalized. The price: the theorem says nothing about `src/dual/*`. The only bridge to the GPU records is
count parity, which is evidence, not proof.

```lean
theorem no_tripalindrome_bits_469_504 :
    ∀ n : ℕ, 2 ^ 468 ≤ n → n < 2 ^ 504 →
      ¬ ((Nat.digits 2 n).reverse = Nat.digits 2 n ∧
         (Nat.digits 10 n).reverse = Nat.digits 10 n ∧
         (Nat.digits 16 n).reverse = Nat.digits 16 n)
```

It is assembled from an axiom-clean soundness theorem and one computation per bit length:

```lean
theorem check_sound (B : ℕ) (plan : Plan) (h : check B plan = true) :
    ∀ n, 2 ^ (B - 1) ≤ n → n < 2 ^ B → ¬ TriPal n          -- propext, choice, Quot.sound only
theorem run_B : check B (planOf B) = true := by native_decide   -- the only compiler-trusting step
```

Trusted base: the Lean kernel; the reader's reading of the statement and of Mathlib's `Nat.digits`; the three
standard axioms; and for `run_B` the `native_decide` axiom(s) (`Lean.ofReduceBool`, in newer versions also
`Lean.trustCompiler`; confirm with `#print axioms` on the pinned version), which means the Lean compiler, the C
toolchain, the runtime, GMP, every `@[extern]`/`@[implemented_by]`/`@[csimp]` in the checker's dependency cone,
and the hardware for days of compute (non-ECC bit flips included). Not trusted: plans, FLINT/LLL, the C and CUDA
code, the Python verifiers, VERIFICATION.md.

## 2. What is hard, what is easy, what is shaky

**Replace Lemma A (lines 301-340) with a nibble lemma.** The orbit argument reduces to: with `r = 4L - B`, every
hex digit `h_j` of a bi-palindrome is below `2^(4-r)` and is a `(4-r)`-bit palindrome, `h_(L-1-j) = h_j`, and `h_0`
is odd. That is the "only if" half of the characterisation at lines 331-340, and it is all nonexistence needs; the
"iff", distinctness and the bijection with viable digits are needed only for count parity. It also gives a closed
form `W_d = (2^(4-r) - 1) * (16^(L-1-d) - 16^(d+1)) / 15`, replacing `level_width` (`src/dual/search_cpu.c:21-27`)
and `orbits.py:53-81`. This is still the **hardest** piece: bridging `Nat.digits 2` and `Nat.digits 16` reversal
to statements about `n / 2^i % 2` (via `Nat.getD_digits`), with a descending induction for the high bit positions
(line 310-312). Estimate 400 to 800 lines.

**Lemma C (lines 363-410) becomes trivial if the checker verifies instead of derives.** Do not formalize cases
(i) to (iv) or `search_shared_prefix` (`search_step.h:133-167`). Let the checker propose `e` and test
`lo / 10^e = hi / 10^e`; soundness is monotonicity of division. Case (ii) and Gap 4 (lines 722-730) vanish: the
test fails on its own and the checker falls back to no prune. Same principle everywhere: check at run time rather
than prove (for example `T' / 10^(e-e') = T` for accumulator reuse, instead of Claim C', lines 387-402).

**Medium:** Lemma D (412-418) via `Nat.self_mod_pow_eq_ofDigits_take` and `Nat.self_div_pow_eq_ofDigits_drop`;
the incremental reversed prefix (needed for speed, mirrors `search_step.h:246-249`); Rule 2 (445-471), a
Finset-sum bound over subset sums with centred residues, about 200 lines; the DFS induction with invariant
`n % 16^d = lo % 16^d ∧ n / 16^(L-d) = lo / 16^(L-d) ∧ lo ≤ n ≤ lo + W`.

**Easy:** Lemma B (356-361); Rule 1 (420-428); Rule 4 (530-538) is `decide`; Rule 3 (511-520) is already Mathlib's
`Nat.eleven_dvd_of_palindrome` and can be omitted, since every length ended with 0 leaves (`docs/RESULTS.md`
table, lines 197-209).

**Paper argument:** I found no error in Lemmas A to D or Rules 1 to 4; I rechecked `M(H(4j+t))`, the per-level
orbit counts, the `rho + W_d < 2*10^k` step and the window inequality by hand. Underspecified or worth flagging:

- Lines 310-312 ("followed down through the composite") is a sketch of an induction on `j`; fine, but it is the
  step a formalization must spell out.
- `rev_p` and `a_i` (lines 297-299) are used without stating `p <= D(n)`.
- **Counts depend on the cut.** `search_cpu.c:231-234` resets `prefix` to 0 at the cut depth, which disables
  Rule 2 at that node (inventory row, line 562). So node and prune totals are a function of the recorded cut, and
  a Lean checker matches the GPU counts only if it takes the cut from the completion record and mirrors the
  counter semantics (`search_step.h:214-215, 219, 231, 257`) and "every window must hold" with early exit
  (`search_step.h:96-104`).
- Line 286 pins citations to commit `5f28f91`; my line reads of the current worktree agree for
  `search_step.h`, but the `search_cpu.c` cut is now at 231-234, not 215-218.

## 3. Checker design, throughput, compute

**Re-run the DFS in Lean with the plans as the only hints.** The plan windows are already the compact
certificate: one validity check per window (`negabs`, `span` against the masks, as `verify_plan.py` does) covers
all subset sums of a subtree symbolically. Per-node witnesses would be about 6.0e11 records, larger and slower
than recomputing. The only useful export from the GPU side is the recorded cut and the per-bit-length counts.
I see no decomposition that shrinks the node count without new mathematics; do not budget for one.

Use `Nat` (GMP) arithmetic, not `UInt64` limbs: proofs stay simple. Plans become generated `.lean` files of
`Nat` literals (at most 8 levels by 128 windows of about 253-bit numbers per bit length, `plan_format.md:33-34`).

Throughput. The C reference does hex 126 (130,966,069,158 nodes) in 1430.6 s on 32 threads
(`docs/RESULTS.md:206`), about 2.9e6 nodes/s per thread. Compiled Lean with boxed GMP naturals (allocation per
operation, 10 to 30 bignum operations per child) should be 10 to 30 times slower: **1e5 to 5e5 nodes/s per core,
planning figure 2e5.** Hex 118 to 126 sum to 600,008,478,006 nodes:

| Scope | Nodes | Core-hours at 2e5/s | Wall on 16 cores |
|---|---|---|---|
| hex 119 (cheapest) | 1.30e10 | 18 | about 1.1 h |
| hex 126 (largest) | 1.31e11 | 182 | about 11 h |
| hex 118 to 126 | 6.00e11 | 833 | about 52 h (range 21 to 104 h) |

Parallelism: `Task.spawn` over frontier nodes works in compiled pure code, but one multi-hour `native_decide` has
no checkpoint. Prefer a proved split: `checkTop B c` enumerates to depth `c` and compares survivors with a
literal frontier array; generated files each prove `chunk_i : (frontier.extract a b).all checkSub = true` by
`native_decide`; a proved lemma glues the chunks. `lake build` then parallelizes and resumes for free.

Critical caveat: `native_decide` runs through the IR interpreter unless the checker module is precompiled
(`precompileModules := true`). Interpreted, expect another 5 to 20 times slowdown. Keep the checker in a
Mathlib-free library so it can be precompiled.

## 4. Milestones

| Stage | Deliverable | Effort |
|---|---|---|
| 0 | Toolchain pinned; unverified Lean DFS (Rules 1, 4) as `lake exe`; nodes/s measured, interpreted versus precompiled, `Task` scaling | 1 day |
| 1 | First real theorem: `∀ n, 16 ≤ n → n < 2^64 → ¬ TriPal n` (below 16 the hits 1, 3, 5, 7, 9 exist, VERIFICATION.md:685). Nibble lemma, verified prefix, Lemma D, Rules 1 and 4, DFS soundness, no plans. Counts compared with the Python DFS for `B = 5..84` (lines 678-682) | 1 to 2 weeks |
| 2 | Rule 2 and plan embedding; theorem at one mid length whose plan has levels (hex 100, `README.md:235`) | 1 week |
| 3 | Chunked proof and cut parameter; all four bit lengths of hex 119; node and prune totals equal to the records | 3 to 5 days plus about 1 h compute |
| 4 | Hex 118 to 126, then 127 and 128 for `2^512` (8.24e11 nodes in total) | 2 to 4 days of compute |

Stop after stage 1 if measured throughput is below about 3e4 nodes/s per core.

## 5. Lean setup

- Install with `elan`; take the toolchain from the `lean-toolchain` of a tagged Mathlib release, pin Mathlib by
  tag in the lakefile and commit `lake-manifest.json`. I cannot verify current version numbers offline; do not
  track master. Fetch oleans with `lake exe cache get`.
- Layout, a separate `lean/` directory: `TripalChecker` (core Lean only, executable definitions, precompiled),
  `TripalProof` (imports Mathlib, `check_sound`, no `native_decide`), `TripalRun` (generated plan literals and
  chunk theorems, the only place `native_decide` appears), `Main.lean` (same checker as `lake exe`, prints counts).
- Confinement: a test file with `#print axioms check_sound` expected to show only the three standard axioms, and
  a text check that `native_decide` occurs only under `TripalRun/`. A literal single theorem is possible only with
  the unchunked `Task` design.
- Windows: native Lean works for stages 0 to 2. Precompiled modules have been fragile on Windows, so run stages 3
  and 4 in the existing WSL Ubuntu-24.04 (`README.md:234`), with the checkout on the Linux filesystem.
- Generated plan files and logs stay under ignored `bin/` or are regenerated from recorded plan hashes.
