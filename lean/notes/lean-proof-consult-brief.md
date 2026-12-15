# Consultation brief: a Lean 4 nonexistence proof for the dual-lattice search

You are one of three independent consultants (the others are different models). Your answer is design advice for
the orchestrator, who will synthesize the three. Do not coordinate with the others.

## Scope and rules

- READ ONLY. Do not edit, create or delete any file except your report file named at the bottom. Do not build,
  run tests, run any executable, install anything or touch the GPU. The machine is shared with sessions that need it
  quiet.
- Repository (worktree): C:\Users\mtsch\multibase-palindrome-search-worktrees\gpu-dual-lattice
- If any file named below is missing, STOP and write a report that says BLOCKED and names it.
- No em-dashes (U+2014) in your report.

## Background

The project searches for integers that are palindromes in bases 2, 10 and 16 simultaneously. The current result is
that none exist in a range of lengths (hex 118 to 128, that is bit lengths 469 to 512), established by an exhaustive
pruned depth-first search (a port of MuditAtrey's certified dual-lattice search) run on CUDA and CPU, with parity
against the reference engine, enumeration audits and a sampled prune oracle. The pen-and-paper soundness argument
is in docs/VERIFICATION.md, section "Soundness of the dual-lattice search prunes" (about lines 272 to 826): notation,
Lemmas A to E, Rules 1 to 4 (2-adic test, dual-lattice 5^K window certificate, mod 11 leaf sieve, leaf palindrome
check), the inventory of discard paths, "Gaps and assumptions" and the oracle specification. Plans (per bit length
tables) are produced by an untrusted generator and checked by experiments/dual_lattice/verify_plan.py; their format
is experiments/dual_lattice/plan_format.md. Search code: src/dual/*.c, *.h. Independent Python: orbits.py,
prune_oracle.py, oracle_rules.py, enumeration_tree.py. Node counts: hex 118 to 126 total about 6.0e11 nodes.

Owner's idea, as logged: a formal nonexistence proof checked in Lean 4. Controller's earlier sketch: (1) formalize
Lemmas A to D and Rules 1 to 4, (2) a Lean search/checker proved sound that re-runs the DFS with the plans as the
only untrusted hints, executed compiled (native_decide style), counts cross-checked against the GPU records; measure
Lean throughput at a small length before committing compute.

Known facts from a web search: plain `decide` / kernel reduction is impractical at this scale; `native_decide` adds
the axiom Lean.ofReduceBool (trusts the compiler); the four colour theorem precedent is a checker proved sound and
run by compiled evaluation; certificate-import by reflection (PBLean) is an alternative pattern.

## Questions to answer

1. Is the approach sound and feasible? What exactly would the final Lean theorem state (write it as a Lean 4
   statement using Mathlib's `Nat.digits`), and what is the trusted base?
2. Which parts of the soundness argument are hardest to formalize, and which are easy? Point at specific lemmas and
   rules by name and line number in docs/VERIFICATION.md. Flag anything in the paper argument you think is wrong or
   underspecified.
3. Checker design: re-run the DFS inside Lean versus check an exported certificate (for example per-node prune
   witnesses) versus a hybrid. Estimate throughput (nodes per second for compiled Lean on one core, and whether it
   can be parallelized with Task) and total compute for one hex length and for hex 118 to 126. Is there a smarter
   decomposition that makes the computation much smaller (for example proving whole families of prunes
   symbolically)?
4. A staged milestone plan: what is the smallest first milestone that yields a real, checked Lean theorem (for
   example nonexistence at some small hex length where the plain search finishes quickly), and what follows.
   Include rough effort per stage.
5. Lean setup advice: Lean and Mathlib versions, project layout, how to keep native_decide confined to one clearly
   labelled theorem, and how to run it on Windows.

Be concrete and skeptical. Cite file paths and line numbers for every claim about the repository.

## Report

Write your full answer to the report file given in your dispatch command (an absolute path), in Markdown, at most
about 1500 words. That file is the only return channel.
