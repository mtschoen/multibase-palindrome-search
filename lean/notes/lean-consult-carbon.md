# Lean 4 Nonexistence Proof Consultation (Carbon)

## 1. Feasibility, Final Theorem Statement, and Trusted Base

**Verdict: Sound and feasible**, provided two implementation traps are avoided from day one:
1. The hot DFS loop must use fixed-width 32/64-bit limbs (`UInt32` in `UInt64`, mirroring `src/dual/core.h:8-11`), **not** `Nat` or `BitVec 512` (in Lean 4, `BitVec w` wraps `Fin (2^w)`, which compiles at runtime to heap-allocated GMP bigints for `w = 512`).
2. The executable checker must reside in a Mathlib-free Lake library with `precompileModules = true` and `Task.spawn` frontier parallelism.

Note scope (`docs/RESULTS.md:264-269`, `README.md:70-74`): certifying hex 118 to 126 (`B = 469..504`, or `B = 469..512` for hex 118 to 128) proves nonexistence on `[2^468, 2^504)` (respectively `[2^468, 2^512)`), not all `n > 9`, unless lower bit lengths are also run in Lean.

### Final Lean 4 theorem statement

Mathlib's `Nat.digits b n` (`Mathlib.Data.Nat.Digits.Defs`) is little-endian with no trailing zeros (`Nat.digits b 0 = []`). Because `List.Palindrome` (`Mathlib.Data.List.Palindrome`) is reversal-invariant, little-endian digits preserve palindrome semantics for every `n > 0` (`0` is excluded by the lower bound):

```lean
import Mathlib.Data.Nat.Digits.Defs
import Mathlib.Data.List.Palindrome

def IsBasePalindrome (b n : Nat) : Prop :=
  List.Palindrome (Nat.digits b n)

theorem no_tribase_palindrome_hex_118_126 :
    ∀ n : Nat, 2 ^ 468 ≤ n → n < 2 ^ 504 →
      ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)
```

(Replace `2 ^ 504` with `2 ^ 512` to include hex 127 and 128.)

### Trusted computing base (TCB)

- **Kept in TCB**: Lean 4's kernel; standard Mathlib axioms (`propext`, `Quot.sound`, `Classical.choice`); `Nat.digits`, `List.Palindrome`, and the 10-line statement above; and, via `Lean.ofReduceBool` (`native_decide`), Lean's LCNF-to-C compiler, bundled Clang (`leanc`), runtime (`libleanshared.dll`, `lean_task_spawn`), and host CPU/RAM integrity during evaluation (mitigated by asserting exact `(nodes, prunes)` equality with the independent GPU/WSL completion records inside the boolean check).
- **Removed from TCB**: All C/CUDA search and driver code (`src/dual/*.c, *.h`, `src/tripal_dual_cuda.cu`), `nvcc`/GPU hardware, FLINT/LLL plan generation, `experiments/dual_lattice/verify_plan.py`, and all pen-and-paper assumptions (`docs/VERIFICATION.md:694-746`).

---

## 2. Soundness Formalization Difficulty and Paper Audit

### Easy to formalize

- **Lemma B (`docs/VERIFICATION.md:356-361`) and Rule 1 abstract step (`420-429`)**: Elementary divisibility (`2^m ∣ 2^p ∣ 10^p` and `2^m ∣ 2^(4(d+1))` for `m = min(p, 4(d+1))`).
- **Rule 2 abstract step (`docs/VERIFICATION.md:445-471`)**: ~40 lines over `Int`. No lattice theory or LLL enters: for `b_o ∈ {0, 1}`, `-neg ≤ ∑ b_o v_o ≤ pos`, so `0 ≤ ∑ b_o v_o + neg ≤ pos + neg ≤ span < Q`, matching the canonical residue mod `Q = 5^K`.
- **Rules 3 and 4 (`docs/VERIFICATION.md:511-539`)**: `10 ≡ -1 (mod 11)` index pairing for even `D`, plus list palindrome reflection. (At hex 118 to 128 every bit length had `0` leaves, `docs/RESULTS.md:274`, so Rule 3 is optional there, though trivial to keep for small-length count parity.)
- **Lemma D (`docs/VERIFICATION.md:412-419`)**: ~50 lines bridging big-endian `a_i(n)` (`298-299`) to little-endian `Nat.digits 10 n` via `Nat.ofDigits`.
- **Lemma E (`docs/VERIFICATION.md:571-660`)**: In C/CUDA, `E1-E6` cover mutable `wide_and_not` undo (`581-589`), frontier expansion (`611-618`), GPU budget preemption/resume (`620-634`), buffer-overflow retries (`636-646`), and sharding (`648-653`). In pure functional Lean over per-level free-orbit subset sums (`experiments/dual_lattice/enumeration_tree.py:82-103`), `E1` and `E3-E6` vanish completely, and `Task.spawn` reduces by `rfl` because `(Task.spawn f).get = f ()` holds definitionally in `Init.Core`.

### Hardest to formalize

1. **Gap 1: Fixed-width Montgomery and base-`10^9` decimal refinement (`docs/VERIFICATION.md:694-705`, `src/dual/wide.h`, `decimal.h:44-84`, `montgomery.h:93-154`)**: Proving 8-limb `UInt32` CIOS `montgomery_multiply` and `residue_from_wide` exact modulo `5^K` (`K ≤ 109`, `5^109 < 2^253 < R/2`) without intermediate overflow, and proving 18-chunk base-`10^9` `decimal_add` faithful to `Nat.digits 10` (~400-600 LOC). *Shortcut*: do not prove `montgomery_init`'s Newton inverse (`montgomery.h:170-172`); compute `(n0, r_squared)` untrustedly and check `N * n0 ≡ -1 (mod 2^32)` and `r_squared_nat = 2^512 % 5^K` with a 3-line boolean guard.
2. **Lemma C / Claim C' and parent `reversed` reuse (`docs/VERIFICATION.md:363-410, 435-442`, `src/dual/search_step.h:133-167, 246-251`)**: Chunk-wise comparison against `10^k - W_d`, backward scan over `9`s, and proving `lo_c ≤ hi_parent - 1` so incremental reuse of `frame.reversed` holds on non-palindrome `lo_c`.
3. **Lemma A (`docs/VERIFICATION.md:301-340`) and Gap 2 (`706-712`) - if attacked directly**: Casework on `r = 4L - B` and verifying imperative union-find (`src/dual/plan.c:93-123`). *Bypass*: emit an untrusted `(H, M)`-spanning forest per `B` and verify a ~30-line decidable cover predicate (masks partition `0..B-1`; spanning edges are valid `H`/`M` pairs rooting `F` at `B-1` and forced-0 sites at `≥ B`; masks at level `> d` have no bit `< 4(d+1)` and `W_d ≥ 1`). This proves bi-palindrome completeness and Lemma B in ~80 case-free lines.

### Underspecified or fragile points in the paper argument

1. **Unpadded hex length bridge (`docs/VERIFICATION.md:331-333`)**: `2^(B-1) ≥ 16^(L-1)` is a parenthetical remark, yet in Lean it is the load-bearing lemma ruling out leading-zero hex digits so `List.Palindrome (Nat.digits 16 N)` matches fixed-width `4L` involution `H`. Also, for small-range theorems `9 < n < 2^B`, bit length `B = 4` (`[8, 16)`) straddles `9` (`685`): it contains both `9` (a hit) and `15 = 0xF` (not a hit), so `B = 4` must be searched with hits `≤ 9` filtered.
2. **Orbit cardinality collapse (`docs/VERIFICATION.md:313-316`)**: `{4j+t, 4j+3-r-t, 4(L-1-j)+t, 4(L-1-j)+3-r-t}` has size 1 or 2 (not 4) at the middle digit `j = L-1-j` of odd `L` or fixed points `t = (3-r)/2` (`r ∈ {1, 3}`), and `F` collapses at `L = 1`. Summing `2^s` over a 4-tuple instead of a deduplicated `Finset` double-counts masks.
3. **Hidden coupling in Rule 2 truncation (`docs/VERIFICATION.md:483-486`, `src/dual/search_step.h:118-120`)**: Reducing `R mod 2^word_bits` modulo `5^K` is only sound because Lemma A.4 guarantees `W_(d-1) ≥ 1`, forcing `p ≤ D - 1` and `R < 10^(D-1) ≤ lo < 2^B ≤ 2^word_bits` (if `p = D` occurred, `rev_D(lo)` could exceed `2^512`). Likewise, digitwise nines'-complement `10^k - W_d` (`src/dual/search_cpu.c:92-99`) silently relies on `W_d ≥ 1` not to wrap; use direct subtraction in Lean.
4. **Sign-convention drift and stale fault table**: `neg` is positive (`neg ≥ 0`, `span ≥ pos + neg`) in `docs/VERIFICATION.md:455-457` (where the `span ≥ Q` proof at `469-471` actually holds, though `src/dual/plan_load.c:108` requires `span < Q`), versus negative (`neg ≤ 0`, `span = pos - neg`) in `experiments/dual_lattice/plan_format.md:30-31` and `verify_plan.py:44-53`. Also, the discard table (`556`, frozen at `5f28f91` per `285`) lists `DUAL_AUDIT_FAULT` 1-4, omitting faults 5-7 (`src/dual/audit.h:33-39`), including fault 6 inside `src/dual/search_step.h:262-267`.

---

## 3. Checker Design, Throughput, Compute Budget, and Decomposition

### Re-run DFS in Lean vs exported per-node certificate

**Re-running the DFS inside compiled Lean with the `.plan` files as the only untrusted hints wins decisively.**

Exporting per-node prune witnesses (PBLean / `experiments/dual_lattice/prune_oracle.py` style) fails on I/O and buys almost nothing:
- Across hex 118 to 126 there are `600,008,478,006` (`6.00e11`) nodes and `450,006,358,469` prunes (`docs/RESULTS.md:199-207`). Even a bit-packed 2-to-8-bit pre-order stream is **150 to 600 GB**, making Lean I/O-bound.
- Rule 1 prunes have **no witness** (the checker must still compute `p` and `rev_p(lo_c) mod 2^m`). For Rule 2, windows are sorted tightest-first (`src/dual/plan_load.c:129`), so window 0 or 1 rejects nearly every time.
- The 44 `.plan` files (< 1 MB total) **already are** the compact hybrid certificate. Keep `cut = 12` (`src/dual/search_cpu.c:231-234`) in Lean so per-length `(nodes, prunes)` match the GPU completion records to the single node.

### Throughput and compute estimates (Ryzen 9 7950X3D, 16 cores / 32 threads)

- **C baseline (`docs/RESULTS.md:3, 199-215`)**: `6.00e11` nodes (hex 118-126) in `5,079 s` = **`118M` nodes/s across 16 cores**, or **`~7.4M` nodes/s per physical core** (`~135 ns/node`).
- **Compiled Lean (`precompileModules = true`, `leanc -O3`)**:
  - With fixed-width `UInt32`-in-`UInt64` limb structs: ~2.5x-3.5x C overhead (boxing/Perceus RC checks), yielding **`~2.0M-3.0M` nodes/s on 1 core**.
  - With `Task.spawn` over ~4,000 subtrees expanded at frontier depth 12 (`src/dual/frontier.c:93-132`): near-linear ~14x-15x scaling across 16 cores (zero shared mutable state) = **`~35M-40M` nodes/s**.
  - *(Trap comparison: GMP `Nat` / `BitVec 512` drops to `~300k-500k` nodes/s/core, ~28 h on 16 cores; omitting `precompileModules` runs `ir::run_boxed` at `< 100k` nodes/s/core.)*
- **Total compute (limb structs, `~2.5M`/s 1-core, `~38M`/s 16-core `Task.spawn`)**:
  - **One hex length**: hex 119 (`1.30e10` nodes) **~6 min** 16-core (~1.4 h 1-core); hex 118 (`5.25e10` nodes) **~23 min** 16-core (~5.8 h 1-core); hex 126 (`1.31e11` nodes) **~57 min** 16-core (~14.5 h 1-core).
  - **Hex 118 to 126 (`6.00e11` nodes)**: **~4.4 hours** on 16 cores (~67 hours 1-core). Adding hex 127-128 (`8.24e11` nodes total): **~6.0 hours** on 16 cores.

### Can symbolic pruning of families make the computation much smaller?

**No cheap symbolic decomposition shrinks the `6.0e11` tree:**
- Half of all bit lengths (`B mod 4 ∈ {1, 2}`, 1 free orbit/level) **already take 1 to 69 nodes** per bit length at hex 118 to 128 (`bin/dual_lattice/completions.jsonl:9-50`).
- All `6.0e11` nodes sit in `B mod 4 ∈ {3, 0}` (`2` free bits/level). Before the first dual level (`d = 37` at `B = 472`, `d = 40` at `B = 512`), each level reveals `4 log10(2) ≈ 1.204` decimal digits, so Rule 1 constrains `~1.204` parity bits and leaves an irreducible `2^((2 - 1.204)d) ≈ 2^(0.796 d)` subtrees (`~7e8` to `~3.8e9` nodes by `d = 37..40`) whose prefixes *genuinely satisfy* `N ≡ rev_p(N) (mod 2^p)`.
- A 1D `5^K` hyperplane over `u = 2(depth_max - 1 - d)` remaining orbits lives in a dual lattice of covolume `(5^K)^(u-1)`; by Minkowski its expected `L_1` span/modulus ratio is `~(u / 2e) 5^(-K/u)`, which cannot drop below `1` until `K ≈ u` (`d = 37, K = 42, u = 42` in `472.plan:6-9`, ratio `0.948`). Pushing 5-adic rejection shallower (`d = 30..36`, where `5^p > 2^u`) requires higher-dimensional zonotope/CVP certificates or huge meet-in-the-middle tables - poor ROI against a 4.4-hour 16-core run.

---

## 4. Staged Milestone Plan

1. **Stage 1 - Smallest end-to-end theorems (2-adic `Nat` DFS, kernel `decide` + `native_decide`)** *(3-5 days, ~750 LOC)*:
   Formalize `IsBasePalindrome`, `(H, M)`-spanning-tree orbit validator, Lemma F/D, Rules 1 and 4, and pure `Nat` DFS. Prove:
   - `16 ≤ n < 2^24` (hex 2-6, 152 nodes) via **pure kernel `decide`** (zero `Lean.ofReduceBool`, validating the spec bridge);
   - `9 < n < 2^80` (`B = 1..80`, ~11.5k nodes, covering `B = 4` hits `{1,3,5,7,9}` and power-of-ten straddles `B = 20, 24, 44, 67` from `experiments/dual_lattice/test_parity_cpu.py:53-54`) in `< 0.1 s` via `native_decide`.
2. **Stage 2 - Rule 2 dual-lattice plan verifier over `Nat`/`Int`** *(2-3 days, +400 LOC)*:
   Add plan structs, window validation, and Rule 2 soundness. Certify **hex 24 (`B = 93..96`, 3,644 nodes)** - the smallest tested hex length with dual plans at all four bit lengths (`test_parity_cpu.py:267-278`) - and **hex 64-65 (`1.40e6` nodes, `test_verify_plan.py:5`)** with exact count parity.
3. **Stage 3 - Fixed-width limb refinement, `precompileModules`, and `Task.spawn` benchmark** *(5-8 days, +1,000 LOC)*:
   Refine `Nat` state to `Wide512`, 18-chunk `Dec162` (Lemma C `search_shared_prefix` + `reversed` reuse), and 8-limb CIOS `Residue256`; add `Task.spawn` frontier split (`cut = 12`). Benchmark at **hex 80 (`3.02e7` nodes)** and **hex 100 (`3.11e8` nodes, `completions.jsonl:1-8`)**; require `≥ 1.5M` nodes/s/core (`< 15 s` on 16 cores at hex 100) before Stage 4.
4. **Stage 4 - Production certification of hex 118 to 126 (and 127-128)** *(2 days + ~4.5-6h quiet compute)*:
   Codegen Lean plan constants from verified `.plan` files, assert exact `(nodes, prunes)` against `docs/RESULTS.md:199-210`, and prove the range theorem.

---

## 5. Lean 4 Setup, `native_decide` Isolation, and Windows Execution

- **Toolchain**: Pin an exact matched stable tag in `lean-toolchain` and `lakefile.toml` (e.g. `leanprover/lean4:v4.36.0` with `mathlib` `@ "v4.36.0"`, or latest matched stable release), and always run `lake exe cache get`.
- **Two-library Lake layout under `lean/` (`lean/.lake/` gitignored)**:
  - **`TriPalExec` (`precompileModules = true`, zero Mathlib imports - `Init` only)**: Limbs, generated `PlanData/B469.lean..B512.lean`, orbit/window validators, and `Task.spawn` DFS. Compiles via `leanc -O3` into one small `.dll` in seconds. *(Never set `precompileModules = true` on a library importing Mathlib: Lake will compile hundreds of Mathlib DLLs.)*
  - **`TriPalProof` (`precompileModules = false`, imports `TriPalExec` + `Mathlib.Data.Nat.Digits.Lemmas`, `Mathlib.Data.List.Palindrome`, `Mathlib.Data.ZMod.Basic`)**: `Spec.lean`, refinement/soundness proofs, `NativeCert.lean`, and `MainTheorem.lean`.
- **Confining `native_decide` to one theorem**:
  Define a closed zero-argument boolean `TriPalExec.checkHex118To126 : Bool` (so the kernel never unfolds large plan ASTs) and isolate:
  ```lean
  /-- TRUST BOUNDARY: evaluated by compiled native code (`Lean.ofReduceBool`). -/
  theorem dual_cert_118_126 : TriPalExec.checkHex118To126 = true := by
    native_decide
  ```
  Verify `#print axioms checkHex118To126_sound` has **no** `Lean.ofReduceBool`, and `#print axioms no_tribase_palindrome_hex_118_126` lists only standard axioms plus `Lean.ofReduceBool` (no `sorryAx`). Run a `lake exe tripal_check` CLI wrapper over the same `TriPalExec` function first for progress logging before the single 4.4-hour `lake build TriPalProof.NativeCert`.
- **Windows execution**: Install `elan` natively (`winget install LeanProver.Elan`; bundles `leanc`/Clang, and Lean `≥ 4.19` uses `@response` files for Windows command-line limits). Exclude `lean/.lake` and `~/.elan` from Windows Defender real-time scanning, or run Lake inside the existing `Ubuntu-24.04` WSL2 environment (`AGENTS.md:11`) to avoid Defender `.dll`-load overhead. Set `$env:LEAN_NUM_THREADS = "32"`, `$env:PYTHONIOENCODING = "utf-8"`, and capture background logs under ignored `bin/` via `Start-Process -RedirectStandardOutput` (`C:/Users/mtsch/AGENTS.md:52`).
