# GPU dual-lattice search: design

Working draft. Deleted with the plan when the branch finishes; durable
insight moves into README, docs/RESULTS.md, docs/VERIFICATION.md and code
comments.

## Intent

MuditAtrey's engine ([palindromes-2-10-16](https://github.com/MuditAtrey/palindromes-2-10-16),
MIT) certified that no integer above 9 below 2^472 (118 hex digits) is a
palindrome in bases 2, 10 and 16. This repository's own bound is 2^255.
The owner wants to push the certified bound meaningfully past 2^472, with
about 2^512 (128 hex digits) as the bar for "meaningful", by porting his
method to the RTX 4090. Matching 2^472 faster is not the goal on its own.

## Goals

1. **Measure first (gate).** Build his engine unchanged and time hex lengths
   119, 120 and 121 in his certified configuration
   (`TP_DUAL=1 ./tripal hexdfs --hex-from L --hex-to L --r5 0`). Fit the
   per-hex-digit growth of node count and wall time, combining these points
   with his published 116 to 118 rows (`results/per_length.csv`).
   Project the cost of reaching 128 hex digits on his CPU engine and on a
   GPU engine at plausible speedups (3x, 10x, 30x).
2. **Only if the projection makes ~2^512 reachable in days of 4090 time:**
   a CUDA search, `src/tripal_dual_cuda.cu` (name is the builder's call),
   that reproduces his certified configuration exactly:
   - hex digit pairs chosen outside-in over the four leading-width families;
   - the 2-adic test (shared decimal prefix of the node interval, mirrored,
     against the fixed low bits);
   - the dual-lattice window certificate at the levels his engine uses
     (default: the shallowest 8 levels that yield at least one window);
   - an exact leaf check in bases 2, 10 and 16.
3. Integers wide enough for every supported length: at least 512 bits of
   value (his engine supports up to 128 hex digits; supporting more is
   welcome but not required).

## Non-goals

- The 5-adic reach tables (`r5_build`). They are memory-bound and the dual
  certificate superseded them past 115 hex digits. May come later as a
  separate decision.
- His lattice enumeration (`TP_CVP`) and Fourier certificate (`TP_SPEC`).
  Both steer by floating point and are excluded from his certified runs.
- Bloom filters, the digit-sum sieve, the mod 11 sieve, sharding across
  machines. Optional speedups can come later, each with its own controls.
- Replacing or changing the existing programs in `src/` and `experiments/`.
- Long runs on chonkers or llamabox now. Both are heavily loaded; long runs
  happen only when the owner says a machine is quiet.

## Anti-goals (failure even if it "works")

- Any pruning step whose soundness depends on floating point, on an
  unverified LLL output, or on a heuristic.
- Claiming a bound from a length without an explicit completion record, or
  from a run whose node accounting does not reconcile.
- A fast GPU engine that has never been shown to find a planted solution.
- Copying his code without credit. Ported code carries an attribution header
  and the README credits him and links his repository.

## Constraints

- Hardware: RTX 4090 (24 GB) on chonkers (Windows 11, nvcc 13.2, clang 22,
  Python 3.13). WSL Ubuntu 24.04 is installed on chonkers. llamabox has three
  RTX 2080 Ti (11 GB each; one intermittently drops off the PCIe bus, so
  only two may be visible at a time) and passwordless sudo, but is also
  loaded. The CUDA engine should run on both machines' architectures
  (sm_89 and sm_75) so lengths can be split across GPUs.
- His engine needs a POSIX environment and FLINT for the dual certificate.
  Step 1 builds it in WSL on chonkers (or llamabox) with the distribution's
  `libflint-dev` and GMP/MPFR packages.
- Repository rules (AGENTS.md): raw logs, JSONL and binaries stay under
  ignored `bin/`; publish counts and reproduction commands; only completed
  lengths count; aggregate counts with arbitrary-precision integers.
- Agent work stays on Anthropic seats for this project (owner, 2026-12-08).

## Decided

- Order: measure (step 1) before porting (step 2). Step 2 starts only if
  step 1's projection supports ~2^512.
- GPU structure: the host builds the per-length plan (orbits, viable digit
  pairs per level, dual-certificate levels), expands the top of the tree to
  a frontier of independent subtrees, and the GPU searches subtrees with an
  explicit per-thread stack. Survivors that reach a leaf are verified
  exactly (on device or host; builder's call).
- Soundness of the dual certificate must not depend on the LLL
  implementation. LLL only proposes multipliers lambda. For each level, an
  independent exact step recomputes, for every proposed lambda, the
  centered residues `v_c = lambda * M_c mod N` (N = 5^K), their negative
  and positive sums, and the window span, and discards any lambda whose
  span is not below N. Any LLL source (FLINT in WSL, fpylll, his engine's
  output) is acceptable for proposing lambdas.
- Trust bar for the GPU engine, all required before any claimed bound:
  1. Exact node, leaf and hit counts equal to his engine (same
     configuration) on every length where both can run in reasonable time,
     including at least one length at or above 100 hex digits.
  2. Weak-palindrome controls (`TP_WEAKPAL=J` semantics: last J decimal
     digits mirror the first J) find exactly the same set as his engine and
     as the unpruned search, for J from 3 to 9 at small lengths.
  3. Planted solutions (`TP_OFFSET=c` semantics: search for N with N + c a
     decimal palindrome) are found at full size, including at least one
     length at or above 116 hex digits with the dual certificate active.
  4. Agreement with this repository's exact pruner (assignments covered,
     hits) below 2^255 where the two count the same quantities.
- Credit: README section and source header naming MuditAtrey and linking
  his repository and the relevant files (`engine/src/search.c`
  functions `hexdfs`, `dual_build`, `dual_pass`).

## Calls made after the builder check (orchestrator's calls, owner may reverse)

- **Parity is against a shared plan.** A copy of his engine gets a minimal
  patch that dumps each length's plan (viable digit pairs per level, the
  exact lambda/negabs/span windows his FLINT build chose, levels kept) to a
  text file. The GPU engine loads that plan, so node, leaf and hit counts
  must match exactly under his default certified switches. That covers the
  mod 11 leaf sieve too: the GPU implements it because it changes leaf
  counts. Optimizations that change only speed (chunk kernel, carried
  decimal, sibling-shared products) need not be mirrored; only their
  counted results must agree. "Any LLL source" remains true for soundness
  and for production plans, but parity tests use the dumped plan.
- **Patched copy of his engine.** The patch lives in this repository as a
  small diff under `experiments/` with an attribution header (his code is
  MIT); the patched build and its outputs stay under ignored `bin/`.
- **Step 1 sizing.** Lengths 119 to 121 can take hours each, so they run
  only when the owner says the machine is quiet. Builds, his `selftest` and
  short lengths may run now. If a full length is too long, a uniform random
  sample of his `--shard K/N` units gives an estimate, reported as an
  estimate, never as a bound.
- **Trust bar 4 is hits-only.** Below 2^255 the two engines count different
  quantities, so the comparison is the hit set per length plus the
  closed-form candidate count per family.

## Left to the builder

- File layout, kernel decomposition, frontier depth, load balancing scheme
  (static frontier vs. work stealing), and occupancy tuning.
- Montgomery arithmetic word size on device (32-bit limbs are likely faster
  on consumer GPUs than emulated 64-bit products).
- Whether the leaf check runs on device or on host.
- Plan-file format between the host precompute and the CUDA program, if
  the precompute is split out (for example, a Python script using fpylll
  writing a text plan with exact integers).
- Test harness shape, within this repository's conventions
  (`build_cuda.bat check`, Python unittest).

## Gate decision rule (owner, 2026-12-08)

~2^512 is the aspiration. If step 1 shows it is out of reach, the GPU port
still goes ahead when it can certify at least one new length past 118 hex
digits in reasonable 4090 time (hours to a few days per length). Step 2
stops only if step 1 shows even length 119 is impractical on the GPU at
plausible speedups.

## Open until step 1 finishes

- The target length range and whether 5^14 reach tables are worth revisiting.
