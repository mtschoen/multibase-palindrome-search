# GPU Dual-Lattice Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure how MuditAtrey's certified search grows past 118 hex digits, then, if one or more new lengths look reachable, port his certified configuration (2-adic test + dual-lattice certificate + exact leaf check) to CUDA and prove it counts exactly what his engine counts.

**Architecture:** Phase 1 builds his engine unchanged in WSL, adds a measurement runner and a growth projection, and stops at an owner gate. Phase 2 adds a plan-dump patch to a copy of his engine (exporting the exact dual-lattice windows), an independent Python verifier for those windows, a shared `__host__ __device__` C core (wide integers, Montgomery arithmetic mod 5^K, per-length plan), a single-threaded CPU reference search over that core, and a CUDA driver that runs host-expanded subtrees on the GPU. Parity against his engine is the oracle at every step.

**Tech Stack:** C11 (clang 22), CUDA (nvcc 13.2; sm_89 RTX 4090 and sm_75 RTX 2080 Ti), Python 3.13 unittest, WSL Ubuntu 24.04 with `libflint-dev libgmp-dev libmpfr-dev` for the reference engine.

**Spec:** `docs/superpowers/specs/2026-12-08-gpu-dual-lattice-search-design.md`

## Global Constraints

- Reference engine: https://github.com/MuditAtrey/palindromes-2-10-16 pinned at `c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21` (MIT). Clone and build it only under ignored `bin/reference/`; never commit its source.
- Certified configuration only: `TP_DUAL=1`, `--r5 0`, and none of `TP_CVP`, `TP_SPEC`, `TP_DUAL_POOL`, `TP_BLOOM`, `TP_SIEVE`. No pruning decision may depend on floating point.
- Parity is exact on `nodes`, `prunes`, `leaves`, `hits` per bit length, against our build of his engine with the same dumped plan. His published counts in `results/per_length.csv` are a sanity reference only (FLINT versions may pick different lambdas).
- Value width: at least 512 bits (hex lengths up to 128). Dual moduli 5^K with K <= 109 (below 2^256).
- Only lengths with an explicit completion record count toward a bound. Sum counts across lengths, shards or GPUs with Python integers.
- Raw logs, JSONL, plans and binaries live under ignored `bin/`. Publish counts and reproduction commands.
- Long runs (any single length above about 10 minutes, and all of 119+) wait for the owner to say the machine is quiet. Builds, unit tests and short lengths may run now.
- Agent lanes use Anthropic models (owner, 2026-12-08).
- Every ported file starts with an attribution comment naming MuditAtrey, linking the reference repository and naming the source function(s) (`hexdfs`, `dual_build`, `dual_pass`, `dual_pass_child`, `prune_check` and friends in `engine/src/search.c`).
- Repository code rules: full-word identifiers, no em-dashes, files under about 500 lines, no hard-coded machine paths.

## Review Focus

- **Bit lengths with B = 1 or 2 mod 4 (leading digits 1 and 3):** his engine skips the dual certificate there; the port must still search them and match counts. Pinned by Task 6 parity lengths.
- **Node intervals that straddle a power of ten** (lo and hi with different decimal lengths): must keep the subtree, never prune. Pinned by Task 6 `test_counts_straddle`.
- **Frontier or hit buffer overflow:** the GPU must split or re-run work, never drop it (this repository already had one survivor-counter overflow). Pinned by Task 7 forced-small-buffer test.
- **A GPU dropping off the bus or a killed run mid-length** (one llamabox 2080 Ti does this): no completion record is written, the length is not claimed, and shards can be re-run individually. Pinned by Task 8 test.
- **Counts above 2^64 when summing shards or lengths:** aggregate with Python integers. Pinned by Task 8 merge test.

---

## Phase 1: Measure growth past 118 hex digits

### Task 1: Build the reference engine in WSL

**Files:**
- Create: `experiments/dual_lattice/build_reference.sh`
- Create: `experiments/dual_lattice/README.md`

**Interfaces:**
- Produces: `bin/reference/palindromes-2-10-16/engine/tripal` (FLINT build), used by every later task.

- [ ] **Step 1: Write `build_reference.sh`** (`#!/usr/bin/env bash`, `set -euo pipefail`). It: checks it runs under Linux; installs `libflint-dev libgmp-dev libmpfr-dev build-essential` with `sudo -n apt-get` only if `/usr/include/flint/fmpz_lll.h` is missing (prints the command and exits 1 if `sudo -n` fails); clones the reference repository into `bin/reference/` if absent; checks out the pinned SHA and refuses to proceed if `git rev-parse HEAD` differs; runs `make native` in `engine/`; then confirms the binary has FLINT by checking that `TP_DUAL=1 ./tripal hexdfs --hex-from 30 --hex-to 30 --r5 0 --threads 2` does not print `--dual needs a FLINT build`.
- [ ] **Step 2: Run it** from the repository root inside WSL: `wsl -d Ubuntu-24.04 -- bash experiments/dual_lattice/build_reference.sh`. Expected: `make` succeeds; final line `reference engine ready: <path> (FLINT <version>)`.
- [ ] **Step 3: Run his self-test only** (not `make test`, which is about 5 minutes on an idle M4): `./tripal selftest`. Expected: exit 0.
- [ ] **Step 4: Write `experiments/dual_lattice/README.md`**: what the directory is, credit and link to MuditAtrey's repository and the pinned SHA, the WSL build command, and the rule that his source and outputs stay under `bin/`.
- [ ] **Step 5: Commit** `experiments/dual_lattice/build_reference.sh experiments/dual_lattice/README.md`.

### Task 2: Measurement runner and growth projection

**Files:**
- Create: `experiments/dual_lattice/measure_growth.py`
- Test: `experiments/dual_lattice/test_measure_growth.py`
- Create: `experiments/dual_lattice/__init__.py` (empty)

**Interfaces:**
- Consumes: the reference binary from Task 1.
- Produces:
  - `parse_hexdfs_output(text: str) -> list[LengthRecord]`, where `LengthRecord` is a dataclass `(hex_length: int, bit_length: int, nodes: int, prunes: int, leaves: int, hits: list[int], seconds: float, complete: bool)`. `complete` is False on any `INCOMPLETE`, `TASK CAP EXCEEDED` or node-budget line, or if the process exit code was non-zero.
  - `fit_growth(rows: list[tuple[int, int]]) -> GrowthFit` with fields `(ratio_per_hex_digit: float, low: float, high: float)`, a least-squares fit of log2(nodes) against hex length, with `low`/`high` from the minimum and maximum consecutive ratios.
  - `project_seconds(fit: GrowthFit, base_hex: int, base_seconds: float, target_hex: int, speedup: float) -> tuple[float, float, float]` (central, low, high).
  - CLI: `python -B -m experiments.dual_lattice.measure_growth run --hex-from A --hex-to B --threads T [--shard-sample N/M]` appends JSONL to `bin/dual_lattice/growth.jsonl`; `... project --published <per_length.csv> --target 128 --speedups 3 10 30` prints a table.

- [ ] **Step 1: Capture a real output fixture.** Run `TP_DUAL=1 ./tripal hexdfs --hex-from 40 --hex-to 41 --r5 0 --threads 2` in WSL and save stdout as `experiments/dual_lattice/fixtures/hexdfs_40_41.txt` (a few lines of counts, not a log dump; keep it under 40 lines). Hand-write `fixtures/hexdfs_incomplete.txt` containing one `INCOMPLETE` line.
- [ ] **Step 2: Write failing tests**:
  - `test_parse_complete_fixture`: two or more records (one per bit length), all `complete`, nodes > 0, `hits == []` above length 1.
  - `test_parse_incomplete_marks_record`: the incomplete fixture yields `complete == False`.
  - `test_fit_exact_ratio`: rows `[(116, 1000), (117, 3000), (118, 9000)]` give `ratio_per_hex_digit` within 1e-9 of 3.0, `low == high == 3.0`.
  - `test_project_uses_speedup`: with ratio 2.0, base (118, 100 s), target 120, speedup 10 gives central 40.0 s.
  - `test_published_rows_parse`: a 3-line CSV snippet in the format of his `results/per_length.csv` parses into `(hex, nodes)` pairs.
- [ ] **Step 3: Run** `python -B -m unittest experiments.dual_lattice.test_measure_growth`. Expected: FAIL (module missing).
- [ ] **Step 4: Implement `measure_growth.py`.** `run` uses `subprocess` with no timeout-with-capture (see the Windows pipe hang note); under WSL invoke via `wsl -d Ubuntu-24.04 -- env TP_DUAL=1 <binary> hexdfs ...`, stream stdout to `bin/dual_lattice/raw/<hex>.txt`, then parse. `--shard-sample N/M` runs N shards chosen uniformly at random (seeded, seed printed) out of M using his `--shard K/M` and records the result as an estimate (`"estimate": true`, scaled by M/N), never as a completion.
- [ ] **Step 5: Run tests.** Expected: PASS.
- [ ] **Step 6: Commit** the module, tests and fixtures.

### Task 3: Owner-gated measurement run (do not start without the owner's go-ahead)

- [ ] **Step 1: Short calibration now:** `run --hex-from 100 --hex-to 104 --threads 8` only if each length finished in under 10 minutes on his M4 per `per_length.csv` (all of 100 to 104 did). Record wall times; these calibrate this machine against his M4.
- [ ] **Step 2: Ask the owner for a quiet window**, stating the expected time of 119 (from Step 1 calibration and the 116 to 118 ratio) and of 120 and 121.
- [ ] **Step 3: In the window**, run 119 fully; run 120 and 121 fully if the projection fits the window, else `--shard-sample`.
- [ ] **Step 4: Project** to 119 through 128 at 3x, 10x and 30x speedups and write a short "Growth past 2^472" section in `docs/RESULTS.md` (counts, times, commands, which rows are estimates).
- [ ] **Step 5: Gate.** Report to the owner. Per the spec's gate rule, Phase 2 proceeds if the GPU can plausibly certify at least one new length past 118 in hours to a few days; otherwise stop here and finish the branch with the report.
- [ ] **Step 6: Commit** the RESULTS.md section.

---

## Phase 2: CUDA port (only after the Phase 1 gate says go)

### Task 4: Plan-dump patch and independent window verifier

**Files:**
- Create: `experiments/dual_lattice/reference_plan_dump.patch`
- Create: `experiments/dual_lattice/plan_format.md`
- Create: `experiments/dual_lattice/verify_plan.py`
- Test: `experiments/dual_lattice/test_verify_plan.py`
- Modify: `experiments/dual_lattice/build_reference.sh` (apply the patch into a second build directory `bin/reference/patched/`)

**Interfaces:**
- Produces: plan file format (text, one key per line, integers in decimal) documented in `plan_format.md`:
  - header: `bits B`, `hex_length L`, `depth_max D`, `reference_sha <sha>`, `flint_version <v>`
  - per kept dual level: `level d`, `modulus_exponent K`, `undecided u`, then `nt` lines `window lambda negabs span` where `lambda` is the plain multiplier mod 5^K (NOT his Montgomery form `lamM`), `negabs` = (-neg) mod 5^K and `span` = pos - neg.
  - trailer: `end`.
- Produces: `verify_plan(path: str) -> PlanReport` and CLI `python -B -m experiments.dual_lattice.verify_plan <plan>`. `PlanReport` has `levels_checked: int` and `windows_checked: int`; any mismatch raises `PlanError` with the level and window index.

- [ ] **Step 1: Write the patch.** Add env var `TP_PLANDUMP=<path>` to `dual_build` in a copy of his `search.c`: after the window list for each kept level is final, write the fields above. Convert `lamM` back to plain lambda by recording `lam` before `fmpz_mul(t, lam, R)`. Nothing else changes; with `TP_PLANDUMP` unset the patched binary must give identical counts to the unpatched one.
- [ ] **Step 2: Write failing tests** in `test_verify_plan.py`:
  - `test_valid_plan_passes`: a plan dumped at bit length 260 (hex 65, family 9/F) verifies with `windows_checked > 0`.
  - `test_tampered_span_fails`: decrementing one `span` by 1 raises `PlanError`.
  - `test_wide_window_rejected`: a window whose recomputed span is >= 5^K raises `PlanError`.
  - `test_patch_is_count_neutral`: patched and unpatched binaries print identical node/prune/leaf/hit counts at hex 64 and 65.
- [ ] **Step 3: Run tests.** Expected: FAIL.
- [ ] **Step 4: Implement `verify_plan.py`** independently of his code: rebuild the orbit masks for bit length B from this repository's own construction (reuse the orbit and alphabet logic in `experiments/exact_pruning.py`; extend it there if it lacks per-orbit masks, keeping its existing tests green). For level d, the undecided orbits are the free orbits whose first level (min over sites s of min(s/4, L-1-s/4)) is greater than d. For each window recompute `v_c = lambda * M_c mod 5^K` centred into (-5^K/2, 5^K/2], `neg` = sum of negative v_c, `pos` = sum of positive v_c, and require `pos - neg == span < 5^K` and `(-neg) mod 5^K == negabs`.
- [ ] **Step 5: Run tests.** Expected: PASS.
- [ ] **Step 6: Commit.**

### Task 5: Shared core: wide integers, Montgomery mod 5^K, length plan

**Files:**
- Create: `src/dual/core.h` (macro `DUAL_HD` = `__host__ __device__` under nvcc, empty under clang)
- Create: `src/dual/wide.h` (fixed-width unsigned integers, at least 512 bits of value; limb size is the builder's call, 32-bit limbs recommended for the GPU)
- Create: `src/dual/montgomery.h` (residues mod N = 5^K, K <= 109, in 256 bits)
- Create: `src/dual/plan.c`, `src/dual/plan.h` (host only)
- Test: `tests/dual_core_test.c`, built and run by a new `check-dual` target in `build.sh`

**Interfaces:**
- Produces (names fixed; types are the builder's):
  - `wide_t`, `wide_add`, `wide_or`, `wide_and_not`, `wide_compare`, `wide_mod_small(const wide_t*, uint32_t) -> uint32_t`, `wide_to_decimal(const wide_t*, char *out) -> int` (digit count).
  - `residue_t`, `montgomery_context`, `montgomery_init(montgomery_context*, int exponent_k)`, `montgomery_multiply`, `residue_add_mod`, `residue_sub_mod`, `residue_from_wide(const montgomery_context*, const wide_t*) -> residue_t`, `residue_from_plain(...)`.
  - `length_plan`, `length_plan_build(length_plan*, int bits)` computing orbits, per-level viable digits (`viable_count[level]`, `viable_digit[level][16]`), per-level set/clear masks, lo/hi at the root; `length_plan_load_dual(length_plan*, const char *plan_path) -> int` (0 ok, non-zero on any format or verification error, re-verifying each window's span against the masks in C as a second independent check).
- [ ] **Step 1: Write failing tests** in `tests/dual_core_test.c`:
  - `montgomery_matches_naive`: 10,000 seeded random pairs for K in {2, 13, 55, 109}: `montgomery_multiply` (after conversion out) equals `(a*b) mod 5^K` computed with schoolbook `wide_t` multiply and long division.
  - `decimal_round_trip`: 1,000 random 512-bit values and the edge values 0, 1, 10^k - 1, 10^k for k up to 154 match a string reference.
  - `free_orbits_match_closed_form`: for every B from 1 to 512, the number of free orbits in `length_plan` equals the exponent of the closed form in [issue 1](https://github.com/mtschoen/multibase-palindrome-search/issues/1): `2*ceil(L/2)-1` for B = 0, 3 mod 4 and `ceil(L/2)-1` for B = 1, 2 mod 4, with L = ceil(B/4). (Per-level viable counts do not multiply to the total when the binary mirror couples levels, so this test counts orbits; Task 6 checks unpruned leaf totals.)
  - `load_dual_rejects_tampered`: the tampered plan from Task 4 makes `length_plan_load_dual` return non-zero.
- [ ] **Step 2: Run** `sh build.sh check-dual`. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep each header under about 300 lines; `plan.c` under 500.
- [ ] **Step 4: Run** `sh build.sh check-dual`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 6: CPU reference search with exact parity

**Files:**
- Create: `src/dual/search_step.h` (`DUAL_HD` per-node logic: 2-adic common-prefix test with straddle handling, dual window test with sibling-shared products, mod 11 leaf sieve, leaf verification in bases 2, 10, 16; test modes weak-palindrome J and offset c)
- Create: `src/dual/search_cpu.c`, `src/tripal_dual_cpu.c` (CLI `bin/tripal_dual_cpu <hex_from> <hex_to> [--plan-dir DIR] [--weak J] [--offset c]`)
- Create: `experiments/dual_lattice/test_parity_cpu.py`

**Interfaces:**
- Consumes: Task 5 core; plans from Task 4 under `bin/dual_lattice/plans/<bits>.plan`.
- Produces: per bit length one line `length B=<b> nodes=<n> prunes=<p> leaves=<l> hits=<comma list> complete=1`, plus `HIT <decimal>` lines. Later tasks parse exactly this format.
- Algorithm source: transliterate `hexdfs` and the `prune_*` helpers in his `engine/src/search.c` restricted to the certified configuration. Node, prune and leaf counting must follow his increments exactly (each child examined increments nodes; a rejected child also increments prunes; a full assignment increments leaves).

- [ ] **Step 1: Write failing parity tests** (`test_parity_cpu.py`; each compares our line with the patched reference engine run with the same plan, 2 threads):
  - `test_counts_small_lengths`: every bit length for hex 1 to 30.
  - `test_counts_dual_active`: hex 64, 65, 80 (dual levels present; assert the plan has at least one level).
  - `test_counts_low_families`: B = 4L-3 and 4L-2 for L in {63, 64} (dual skipped by the reference).
  - `test_weak_palindromes`: `--weak J` for J in 3..9 at hex 20 to 24 yields the same hit sets as `TP_WEAKPAL=J` on the reference, and the same hit set as `--weak J` with pruning disabled (`--no-prune`, which this task adds for testing only).
  - `test_planted_offset`: choose N0 a candidate at hex 40 and P0 a 49-digit decimal palindrome; with c = P0 - N0, `--offset c` reports P0 and the reference with `TP_OFFSET=c` agrees.
  - `test_known_hits`: hex 1 reports exactly 1, 3, 5, 7, 9.
  - `test_counts_straddle`: pick two bit lengths where the reference's `tripal search` diagnostics report `span-straddle nodes` > 0 (find them once and hard-code them with a comment); counts match.
  - `test_unpruned_leaves_match_closed_form`: with `--no-prune`, leaves per bit length equal the closed form from [issue 1](https://github.com/mtschoen/multibase-palindrome-search/issues/1) for every B from 1 to 80, summed with Python integers.
- [ ] **Step 2: Run** `python -B -m unittest experiments.dual_lattice.test_parity_cpu`. Expected: FAIL.
- [ ] **Step 3: Implement.** Explicit stack, no recursion (the same loop becomes the GPU kernel).
- [ ] **Step 4: Run tests.** Expected: PASS. Also run `python -B -m unittest experiments.test_exact_pruning` (must stay green if Task 4 extended it).
- [ ] **Step 5: Commit.**

### Task 7: CUDA driver

**Files:**
- Create: `src/tripal_dual_cuda.cu` (driver: host expands to a frontier, launches, collects)
- Create: `src/dual/frontier.c`, `src/dual/frontier.h` (host frontier expansion using `search_step.h`)
- Create: `tests/tripal_dual_cuda_test.cu`
- Modify: `build_cuda.bat` (build `bin\tripal_dual_cuda.exe` for `-gencode` sm_89 and sm_75; `check` also builds and runs the new test)

**Interfaces:**
- Consumes: Task 5 and Task 6 headers.
- Produces: `bin/tripal_dual_cuda <hex_from> <hex_to> [--plan-dir DIR] [--device N] [--shard K/M] [--frontier-depth D] [--weak J] [--offset c] [--buffer-capacity N]`, printing the same `length ...` line format as Task 6 plus `shard=K/M` when sharded. Shard K of M takes frontier subtrees with index = K mod M.
- Load balancing is the builder's call; it must not change counts.

- [ ] **Step 1: Write failing tests**:
  - in `tests/tripal_dual_cuda_test.cu`: `gpu_matches_cpu_small`: hex 1 to 30 counts equal Task 6 output; `forced_tiny_buffers`: `--buffer-capacity 16` at hex 30 gives identical counts (overflow splits or re-runs, never drops); `shards_sum_to_whole`: shards 0/3, 1/3, 2/3 at hex 64 sum to the unsharded counts.
  - in `experiments/dual_lattice/test_parity_cpu.py` add `test_gpu_counts_dual_active` (hex 64, 65, 80 vs the reference) and `test_gpu_planted_offset` (the Task 6 plant).
- [ ] **Step 2: Run** `.\build_cuda.bat check` from PowerShell. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `.\build_cuda.bat check` and the Python parity tests. Expected: PASS. Coordinate exclusive GPU use (AGENTS.md).
- [ ] **Step 5: Commit.**

### Task 8: Completion records, shard merging, speed benchmark

**Files:**
- Create: `experiments/dual_lattice/run_lengths.py`
- Test: `experiments/dual_lattice/test_run_lengths.py`

**Interfaces:**
- Consumes: the CUDA CLI and line format from Task 7.
- Produces: `run_lengths.py run --hex-from A --hex-to B [--device N] [--shard K/M]` writing one JSONL completion record per (bit length, shard) to `bin/dual_lattice/completions.jsonl` only after a `complete=1` line and exit code 0; `run_lengths.py merge` that reports, per bit length, whether all M shards are complete and the counts summed with Python integers; `run_lengths.py bench --hex H` that times the reference (threads = all cores) and the GPU on the same length and prints the speedup.
- [ ] **Step 1: Write failing tests**: `test_killed_run_writes_no_record` (a fake binary that exits non-zero after printing partial output leaves no record), `test_missing_shard_not_complete` (2 of 3 shards present gives incomplete), `test_sum_exceeds_64_bits` (records with nodes 2^63 and 2^63 sum to 2^64 exactly), `test_duplicate_shard_detected` (two records for the same shard with different counts is an error).
- [ ] **Step 2: Run** `python -B -m unittest experiments.dual_lattice.test_run_lengths`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Short benchmark now** (each under 10 minutes): `bench --hex 100` and `bench --hex 104`. Record the speedups; update the Phase 1 projection with the measured speedup instead of the 3x/10x/30x guesses.
- [ ] **Step 6: Planted control at full size** (owner-gated if over 10 minutes): Task 6's plant procedure at hex 116 with the dual certificate active; the GPU must report P0.
- [ ] **Step 7: Commit.**

### Task 10: Independent soundness audit (every candidate is checked)

Owner request, 2026-12-09. Parity with the reference engine only proves the port is faithful; a logic flaw shared with the reference would pass it. This task checks, independently of his code, that every pruned subtree truly contains no hit and that every unpruned child is visited exactly once. It runs before Task 9, so the docs can describe it.

- [ ] **Step 1: Written proof of the 2-adic test**, from the definitions (hex digits fixed at both ends, the decimal prefix they force, the low bits they force), not from his source. It states exactly when a node may be pruned, including straddling powers of ten and the leading-digit families. An independent reviewer checks it. Put it in `docs/VERIFICATION.md`.
- [ ] **Step 2: Independent prune oracle in Python**, written from the Step 1 proof with Python integers. For every pruned node the native code reports in a sample, the oracle must justify the prune on its own, at full widths (bit lengths up to 512). Sample nodes from every depth and from hex 118 to 128, plus an exhaustive check of every pruned node at small lengths. Any prune the oracle cannot justify is a failure.
- [ ] **Step 3: Enumeration conservation check.** Using per-depth node and prune counts, check that the visited children at depth d+1 equal exactly the expansion of every unpruned node at depth d, with forced orbits accounted for. Check this on both the CPU and the GPU, sharded and unsharded, and across resumes. The check has to show that no subtree is dropped or visited twice by frontier expansion, the cut, resumption, sharding or buffer overflow.
- [ ] **Step 4: Fold plan verification into run_lengths**: `run` verifies every plan with `verify_plan` before using it, and a record names the verified plan hash.
- [ ] **Step 5: Re-audit the certified lengths** (hex 118 and up) with Steps 2 to 4 and record the outcome next to each completion.
- [ ] **Step 6: Commit.**

### Task 9: Documentation

- [ ] **Step 1: Update docs** via the docs-update check: README (new program row in the program table, method paragraph on the dual certificate, credit to MuditAtrey with links), `docs/VERIFICATION.md` (parity, weak-palindrome and planted controls, plan verifier), `docs/ROADMAP.md` (section 1 and 2 now partly superseded), `TEST-REPORT.md` (new test commands), `AGENTS.md` (new test and build commands, WSL reference build).
- [ ] **Step 2: Fold durable insight** from the spec and this plan into those docs, then delete both files.
- [ ] **Step 3: Commit.**

Production runs past 118 hex digits are not tasks in this plan: they start only when the owner schedules a quiet window, and each claimed length needs a complete merged record.
