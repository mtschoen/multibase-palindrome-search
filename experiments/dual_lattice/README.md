# Dual-lattice reference engine and GPU port

This directory holds tooling for measuring and porting the certified search
(2-adic test, dual-lattice certificate, exact leaf check) for palindromes in
bases 2, 10 and 16.

The reference engine is MuditAtrey's
[palindromes-2-10-16](https://github.com/MuditAtrey/palindromes-2-10-16) (MIT),
pinned at commit `c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21`. Credit for the
algorithm and the engine belongs to him.

## Scope

Only his certified configuration is ported: `TP_DUAL=1`, `--r5 0`, and none of `TP_CVP`, `TP_SPEC`,
`TP_DUAL_POOL`, `TP_BLOOM` or `TP_SIEVE`. That is the 2-adic test, the dual-lattice window certificate at the
shallowest levels that yield a window, the mod 11 leaf sieve and an exact leaf check in bases 2, 10 and 16.
The 5-adic reach tables, the lattice enumeration, the Fourier certificate and the Bloom filters are not ported.
No pruning decision depends on floating point. His lattice reduction only proposes window multipliers; the plan
format carries them, and `verify_plan.py` re-derives every window, so a window's soundness does not depend on the
reduction. Values are 512 bits wide (hex lengths up to 128) and dual moduli are 5^K with K at most 109.
Parity is against our build of his engine fed the same dumped plan; his published `results/per_length.csv` is a
sanity reference only. The files under `src/dual/` and the two drivers carry an attribution comment naming
the source functions in his `engine/src/search.c`.

## Build the reference engine (WSL)

From the repository root:

    wsl -d Ubuntu-24.04 -- bash experiments/dual_lattice/build_reference.sh

The Python modules and tests run the reference engine in the WSL distribution `Ubuntu-24.04` unless the
environment variable `DUAL_LATTICE_WSL_DISTRIBUTION` names another one.

The script installs FLINT, GMP and MPFR development packages if needed, clones
the pinned commit into `bin/reference/palindromes-2-10-16/`, builds
`engine/tripal` with `make native`, and checks that the binary has FLINT.

The script also builds a second copy in `bin/reference/patched/` with
`reference_plan_dump.patch` applied (`TP_PLANDUMP=<path>` writes the dual
windows; counts are unchanged). See `plan_format.md`, and check a plan with
`python -B -m experiments.dual_lattice.verify_plan <plan>`.

## CPU reference search

`bin/tripal_dual_cpu <hex_from> <hex_to> --plan-dir <dir>` (built by
`sh build.sh`; sources `src/tripal_dual_cpu.c` and `src/dual/`) runs the same
search single-threaded and prints, per bit length,

    length B=<b> nodes=<n> prunes=<p> leaves=<l> hits=<comma list> complete=1 cut=<c> frontier_depth=0
           frontier_total=1 certified=<0|1>

after one `HIT <decimal>` line per hit (one line in the output; wrapped here). `certified=1` when pruning and the
mod 11 sieve are on and neither `--weak` nor `--offset` is set; the CPU searches the whole tree from the root, so its
frontier is fixed. On Windows the program is `bin/tripal_dual_cpu.exe`. Counts mirror his `hexdfs` in the
certified configuration with `--threads 2` (task cut 12). `--cut 0` mirrors his
single-threaded run, whose counts can differ: a task restarts without a shared
decimal prefix, which switches the dual test off at the cut level. A length
where his engine can build dual levels needs its plan file.
`python -B -m unittest experiments.dual_lattice.test_parity_cpu` compares
counts and hits with the patched reference build. It builds its own copy,
`bin/tripal_dual_cpu_parity`, so it never replaces the production binary.

## GPU driver

`bin\tripal_dual_cuda.exe <hex_from> <hex_to> --plan-dir <dir>` (built by
`.\build_cuda.bat` for sm_89 and sm_75; sources `src/tripal_dual_cuda.cu`,
`src/dual/frontier.c` and the CPU reference files) runs the same search on a
GPU. The host expands each bit length to a frontier (by default the first
depth with at least 16384 subtrees; `--frontier-depth D` fixes it). Each GPU
thread then runs one subtree with the step functions of
`src/dual/search_step.h`. A thread that examines `--node-budget` children
(default 65536) in one launch hands its unfinished stack nodes back to the
host, which queues them for a later launch. This keeps launches short and
balances uneven subtrees. A launch whose output overflows its buffer
(`--buffer-capacity`, default 131072) is not credited. A hit overflow splits
the launch in halves, or re-runs a single subtree with a larger buffer. A
resume overflow grows the resume buffer and re-runs the launch.

The task cut is chosen on the host before the search, exactly as
`search_length` retries it (`--cut`, default 12; `--task-cap`). The restart at
the cut depth is applied by the host or by the GPU, depending on whether the
cut lies above the frontier. `--shard K/M` searches the frontier subtrees whose
index is K mod M. Shard 0 also counts the nodes above the frontier, so the M
shards sum to the whole length. The `length` line has the CPU format, with the frontier the shards partition
(`frontier_depth=<d> frontier_total=<n>`, counted before the shard filter) and `shard=K/M` on a sharded run; HIT
lines come in ascending order. `--weak`,
`--offset`, `--no-prune`, `--no-mod11` and `--diagnostics` behave as on the
CPU tool.

`.\build_cuda.bat check` runs `tests/tripal_dual_cuda_test.cu` against the
plans that the parity tests dump under `bin/dual_lattice/parity_plans`:
- GPU equals the CPU on hex 1-30 at several frontier depths, at cuts 12 and 0
  and with a node budget of 7;
- tiny buffers give identical counts;
- three shards of hex 64 sum to the whole at cuts 12 and 20.

The Python parity suite also compares the GPU build with his engine at hex
64, 65 and 80, on the planted offset, and on the mod 11 pin. These tests skip
when `bin/tripal_dual_cuda.exe` is absent.

### Mod 11 sieve: true digit count

The leaf sieve prunes a number that is not divisible by 11 when its decimal
length is even. Our sieve uses the true digit count. His engine takes the
count from `dec_digits_of`, which returns the digit count of 2^(B-1). For a
number one digit longer than that, his sieve can therefore prune an
odd-length palindrome; we do not copy that prune.

Repro: `TP_DUAL=1 TP_WEAKPAL=1 tripal hexdfs --hex-from 10 --hex-to 10 --r5 0`
omits 1030953209871 = 0xF00999900F (B=40, 13 digits, 2 mod 11), while
`TP_NOMOD11=1` reports it. So does `tripal_dual_cpu 10 10 --weak 1`.

As a result, counts with the sieve on equal his only at bit lengths where
[2^(B-1), 2^B) contains no power of ten. The parity tests compare:
- with the sieve off on both sides (his `TP_NOMOD11=1`, our test-only
  `--no-mod11`), at every length;
- with the sieve on, only at the lengths where no power of ten falls in that
  range.

## Completion records, shard merging, benchmark

`python -B -m experiments.dual_lattice.run_lengths run --hex-from A --hex-to B [--device N] [--shard K/M]
[--plan-dir D] [--dump-plans]` runs `bin/tripal_dual_cuda` one hex length at a time. It appends one JSONL record per
(bit length, shard) to `bin/dual_lattice/completions.jsonl` only when the process exited 0 and all four bit lengths
of the hex length (4H-3 to 4H) printed `complete=1` and `certified=1`. A record holds the counts, hits, cut, the
frontier (`frontier_depth`, `frontier_total`), shard, the plan directory
with a SHA-256 per plan file, the binary SHA-256 and the git commit (`+dirty` when tracked files are modified).
Before the search starts, `run` reads every plan of the hex length once and verifies those bytes in-process with
`verify_plan` (cached plans too); a missing or unsound plan means no search, no record and a non-zero exit. The search
reads a private temporary copy of the verified bytes (`--plan-dir` points at it), which is re-hashed after the run and
must be unchanged. `bench` verifies and copies the plans the same way. A record names `verified_plan_sha256` (SHA-256 per bit
length of the verified bytes) and `plan_verified` (verifier, git commit, levels and windows checked). `merge` refuses
records without a verified plan hash and shards of one bit length whose plan hashes differ. For records written before
this check, `audit-plans --hex-from A --hex-to B [--plan-dir D]` verifies the stored plans and appends one record per
bit length to the sidecar `bin/dual_lattice/plan_audits.jsonl` (the original completion lines are never rewritten);
`merge` accepts a legacy record only when a successful audit (naming its verifier and commit) hashed the same plan
the record says it used. That is weaker, since the old hash was a pre-run snapshot, so `merge` prints per bit length
`verification=in-run` or `verification=legacy-audit` and the verifier commits. `merge --hex-from A --hex-to B`
restricts the summary to records of those hex lengths; the completions file also holds smoke records (hex 100) that
predate plan verification, so production summaries name their range. `python -B -m
experiments.dual_lattice.audit_tieout --hex-from A --hex-to B` ties the enumeration and oracle sample audits of each
hex length to its completion records (plan hashes, production binary hash including the preserved copy under
`bin/dual_lattice/preserved/`, and the production length lines) and exits non-zero on any gap.
`merge` sums the shards of each bit length with Python integers and reports missing shards; two records for one
shard with different counts, shards that disagree on the cut, and the shards of a sharded group (`shard_total > 1`)
that do not all name one frontier are an error (unsharded records need no frontier fields). `bench --hex H` times his engine
(TP_DUAL=1, `--r5 0`, all cores) and the GPU (default adaptive frontier) on the same length, after dumping plans
(not timed), and fails on any count mismatch. Timings are the production (sieve on) runs. When sieve-on counts
differ at a bit length whose range holds a power of ten (the mod 11 sieve rule above), `bench` re-runs both sides with
the sieve off (his `TP_NOMOD11=1`, our `--no-mod11`), untimed, and compares every differing bit length that way;
a difference anywhere else, or with the sieve off, is an error. `counts_equal` therefore covers every bit length.

`run` has no default time cap and no length guard: runs over about 10 minutes, and all of hex 119 and above, wait
for the owner to say the machine is quiet.

### Measured speedup and growth

`run_lengths bench` on this machine (RTX 4090; his engine under WSL with 32 threads, TP_DUAL=1, `--r5 0`; GPU at
the default adaptive frontier; counts equal at all four bit lengths of each hex length; wall seconds of the whole
process, so the GPU figure includes plan loading):

| hex | his engine s | GPU s | speedup |
|---|---|---|---|
| 100 | 2.84, 2.66, 2.79, 2.61 | 2.18, 2.13, 2.18, 2.21 | 1.18x to 1.31x |
| 104 | 17.98 | 15.54 | 1.16x |

At the production lengths (hex 118 to 128, one run each, counts equal per bit length) the GPU port took 4511 s in
total against 7700 s for his 32-thread engine, 1.7x overall; per length the ratio was 1.4x to 1.9x, and 2.1x at hex
127, which may have carried other load. Against 8 threads the ratio is near 4x (hex 100: 9.6 s). The port is a
modest speedup over his engine on this machine, not an order of magnitude. The per-length table, with node counts
and seconds, is in [docs/RESULTS.md](../../docs/RESULTS.md#growth-past-2472).

Growth with length was not monotone. Node totals for hex 118 to 128 are 52.5e9, 13.0e9, 25.3e9, 17.2e9, 52.1e9,
67.9e9, 115.7e9, 125.4e9, 131.0e9, 130.4e9 and 93.8e9; the largest is about 10 times the smallest of hex 119 to 128,
and no length took more than about 27 minutes of reference time or 13 minutes on the GPU. A forecast of about 3x per
hex digit, fitted to his published M4 timings (hex 128 at about 9e4 hours), was wrong and is not used;
`measure_growth.py` (`run` times his engine on a length, `project` extrapolates from his published rows) must not be
read as a predictor. Cost at a new length is known only by running it.

Planted control at hex 116 (B=463, offset planting as in `test_planted_offset`, seed 20261208): the GPU run reported
the planted 140-digit palindrome as the one hit, complete=1 at all four bit lengths, in 116 s.

## Enumeration conservation audit

Checks, independently of the search code, that every child of every unpruned node is examined exactly once on the
CPU and the GPU (frontier expansion, cut, sharding, resumption, buffer growth and overflow re-runs). Both programs
take `--depth-stats` (per bit length and depth: examined nodes by outcome, plus order-independent fingerprints of the
examined set; format in `src/dual/audit.h`) and `--dump-nodes` (one line per examined node, small lengths only).
With neither flag the output and counts are unchanged; the GPU audit runs a separate kernel instance.
`enumeration_tree.py` derives the tree from the definitions with Python integers (no code shared with `src/dual`):
every unpruned node at depth d has exactly 2^(free orbits of level d) children, so `enumeration_checks.py` can require
`examined[d+1] = fan_out(d) x unpruned[d]` and the matching linear fingerprint at every depth, and, with node lines,
replay the native prune decisions over the Python tree node by node.

Build the audit binaries only (nothing else is touched): `sh build.sh audit` and `.\build_cuda.bat audit` write
`bin/dual_lattice/audit/tripal_dual_{cpu,cuda}_audit` and the TEST ONLY fault-injection builds (`DUAL_AUDIT_FAULT`
1 to 5: drop or duplicate a frontier subtree, drop a resumed item, skip a CPU child, replace one frontier subtree
with a copy of another so that every count still balances) that the native tests require the audit to catch. A fault
build prints `fault_build fault=<n>` on every run. Each audit build is stamped with `source_identity.py`'s SHA-256
over the exact files it compiles (every `src/dual` header included); `<binary> --build-identity` prints
`build source=<hex> fault=<n>`. Run an audit:
`python -B -m experiments.dual_lattice.enumeration_audit run --hex H --plan-dir D [--engine cpu] [--engine gpu]
[--matrix base|full] [--shards 2,3,7] [--dump-nodes] [--timeout S] [--production-cpu P] [--production-gpu P]
[--negative-control]`. It refuses (exit 2, no record) a binary whose stamp is not the working tree's identity, and a
fault build unless `--negative-control` is given (then the audit must fail: outcome `negative_control_detected`). It
verifies the plans and runs every configuration (base: CPU, GPU, each shard count, and each engine once without audit
flags, whose length lines must equal the reference's; full adds tiny-buffer resume and overflow runs, other frontier
depths, cuts 0 and 4). `--production-*` runs those binaries without audit flags and compares their length lines too.
Shards of a group are combined only when they cover `0..M-1` once and report the same frontier (`audit_frontier`
depth and subtree count before the shard filter). One record (binary hashes and build identities, verified plan
hashes, configurations with frontier, GPU launch and overflow re-run counts, failures, outcome) is appended to
`bin/dual_lattice/audit/enumeration_audits.jsonl`. Tests: `python -B -m unittest
experiments.dual_lattice.test_enumeration_audit experiments.dual_lattice.test_enumeration_audit_command` (engine-free)
and `experiments.dual_lattice.test_enumeration_audit_native` (builds only the CPU audit binaries; the GPU part fails
on a stale `audit` build and skips when it is absent).

Prune oracle emitter. Node lines (`--dump-nodes`, or a sample with `--sample-nodes SEED [--sample-rates d=s,...]`)
carry what `prune_oracle convert` passes on: `K=`, `window=` (0-based plan-file index of the first failing window) and
`prefix=` (the node's) on dual lines, `prefix=` (the child's, as the search used it) on two_adic lines. `window=` comes
from an audit-side recomputation (a copy of the decision's target and window loop; the production code is not
touched), which is cross-checked against the production dual decision on every examined child of every dual-active
node: a disagreement prints `audit_mismatch B= d= lo=`, the program exits 3 and both audit commands fail (fault 7
perturbs the copy as the negative control). In exhaustive mode the CPU's discarded attempts (a cut whose task count
overflowed, retried shallower) are emitted too, before the next `attempt` line; the oracle checks them as discarded
decisions, and the `sample` counts cover only the final attempt. `--sample-nodes` takes an all-digit seed below 2^64,
and `--sample-rates` is an error without it.
A node at depth d is sampled iff s(d) = 0 or `mix(hash XOR seed) >> (64 - s(d)) == 0` (default s = 0 for d <= 8, 16
deeper), so the CPU, the GPU, every shard split and every resume or re-run emit the same set. After a run the binary
prints `sample B= d= emitted=` per depth (credited work only) and `sample-complete B=` for each complete length;
`sample-config seed= rates=` heads a sampled run. `python -B -m experiments.dual_lattice.oracle_sample_audit run --hex
H --plan-dir D [--engine gpu|cpu] [--seed S] [--sample-rates ...] [--shards 2,3] [--exhaustive]
[--brute-force-below BITS] [--negative-control]` checks the binary's build identity, runs the dump (and each shard
split, whose union of node lines must equal the unsharded run's), converts and checks each dump with the oracle, and
appends an `oracle_sample_audit` record to `enumeration_audits.jsonl`. Fault 6 (`tripal_dual_*_fault6`, a prune of a
child whose tests passed) is the oracle's negative control. Tests: `experiments.dual_lattice.test_enumeration_emitter_native`.

Limits: the audit replays the binary's own prune decisions (their soundness is the prune oracle's job), and a pruned
child's recorded identity is rebuilt from its parent's `lo` and the plan's set mask for that child
(`depth_stats_child_lo`), not taken from what `search_child` evaluated, so a `search_child` that tested a different
child than the one it was asked for would be recorded under the intended identity. Above the `--dump-nodes` lengths it
checks counts and fingerprints, not node lists.

## Rule

His source, builds and run outputs stay under the ignored `bin/` directory.
Never commit them; publish counts and reproduction commands instead.
