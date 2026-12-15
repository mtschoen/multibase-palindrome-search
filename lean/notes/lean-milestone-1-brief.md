# Lean proof, milestone 1 brief

Owner request (2026-12-15): "take a stab at the proof". Goal of the whole effort: a Lean 4 theorem that no integer
in a stated range is a palindrome in bases 2, 10 and 16 at once, checked by a Lean checker proved sound. This brief is
milestone 1 only: a real, checked small theorem plus a measured throughput number. Nothing longer.

## Where

- Worktree: C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof, branch lean-proof (local only, never
  push). Verify `git rev-parse --short HEAD` is 8c3a04a before starting; stop if not.
- Put the Lean project under `lean/` in that worktree. Add `lean/.lake/` to .gitignore. Commit with explicit paths.
- Lean is installed: elan 4.5.0, default toolchain leanprover/lean4 v4.37.0 (`C:\Users\mtsch\.elan\bin`; in a fresh
  PowerShell prepend the user Path if `lean` is not found). Use Mathlib's release matching a toolchain elan can get;
  pin both and run `lake exe cache get` (never build Mathlib from source; if no matching cache exists, change the
  toolchain to one that has it).
- Do not touch drive H. Leave PIDs 3736 and 32664 alone. Do not use the GPU. Do not touch the gpu-dual-lattice
  worktree (another lane is working there) except to read files.

## Read first

- The three design consultations in the gpu-dual-lattice worktree ledger directory
  (.superpowers\sdd\2026-12-08-gpu-dual-lattice-search\): lean-consult-astra.md, lean-consult-carbon.md,
  lean-consult-fable.md. They agree on the approach: a fresh Lean checker proved sound (plans only as untrusted
  hints), not a formalization of the C code; `native_decide` confined to one clearly labelled theorem per result;
  executable checker in a Mathlib-free library with precompiled modules, proofs in a separate library. Where they
  disagree, prefer the simpler option and record your choice.
- docs/VERIFICATION.md section "Soundness of the dual-lattice search prunes" (Lemmas A, B, D, Rules 1 and 4) and
  "Small integer checks run for this section".

## Deliverables

1. Spec: `IsBasePalindrome b n := Nat.digits b n = (Nat.digits b n).reverse` (or `List.Palindrome`, with a proved
   equivalence) and the main statement shape
   `theorem noTriPalindrome (n : Nat) (h1 : lo <= n) (h2 : n < hi) : ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n)`.
2. Theorem A (kernel only, no `native_decide`): a brute-force Boolean scan proved sound, giving the statement for
   `16 <= n < 2^16` or as large as `decide +kernel` (or `by decide` with a structurally recursive checker) handles
   in a few minutes. Positive control: show 9 (and any other known small tri-palindromes, check the repo docs) is
   reported by the checker.
3. Theorem B: a pruned DFS checker (hex-digit-pair orbit tree per bit length, Rule 1 2-adic test, Rule 4 leaf check;
   no dual-lattice Rule 2 yet), proved sound against the spec, for `16 <= n < 2^64` or larger, with the computation
   in a single `native_decide` theorem. `#print axioms` on the soundness theorem must show only standard axioms; on
   the final theorem, standard axioms plus the native computation axiom. Paste those outputs (short) into the report.
   If the full Theorem B proof does not close in this milestone, deliver the checker, the executable, and the proved
   parts, and list exactly which lemmas remain `sorry` (no `sorry` may be in anything you call a theorem in the
   report).
4. Throughput: a `lake exe` benchmark running the Theorem B checker (compiled) on a range with at least 1e7 nodes
   if possible, printing nodes visited and elapsed time; report nodes per second on one thread. Cross-check node
   counts against the repo's Python or completion records where the tree shapes match, and say whether they match.
   Timings are rough: CI jobs share the CPU. Do not assert on wall-clock time in any test.
5. lean/README.md: what is proved, the trusted base, how to build and check (`lake exe cache get`, `lake build`,
   axiom check commands).

## Limits

- No single command longer than about 20 minutes. If something projects longer, stop and report.
- No em-dashes (U+2014) anywhere. Full-word identifiers where Lean style allows.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- If a referenced file is missing, stop and report BLOCKED naming it.

## Report

Write lean-milestone-1-report.md in the same ledger directory (absolute path:
C:\Users\mtsch\multibase-palindrome-search-worktrees\gpu-dual-lattice\.superpowers\sdd\2026-12-08-gpu-dual-lattice-search\lean-milestone-1-report.md):
toolchain and Mathlib versions, theorems proved with exact statements, axiom outputs, the throughput number and
how it was measured, count cross-checks, open `sorry`s, and the recommended milestone 2. Return only status, commit
SHAs, the two theorem ranges, the nodes-per-second figure and concerns.
