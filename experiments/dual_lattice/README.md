# Dual-lattice reference engine and GPU port

This directory holds tooling for measuring and porting the certified search
(2-adic test, dual-lattice certificate, exact leaf check) for palindromes in
bases 2, 10 and 16.

The reference engine is MuditAtrey's
[palindromes-2-10-16](https://github.com/MuditAtrey/palindromes-2-10-16) (MIT),
pinned at commit `c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21`. Credit for the
algorithm and the engine belongs to him.

## Build the reference engine (WSL)

From the repository root:

    wsl -d Ubuntu-24.04 -- bash experiments/dual_lattice/build_reference.sh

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

    length B=<b> nodes=<n> prunes=<p> leaves=<l> hits=<comma list> complete=1

after one `HIT <decimal>` line per hit. Counts mirror his `hexdfs` in the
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
shards sum to the whole length. The `length` line has the CPU format plus
`cut=<c>` (and `shard=K/M`); HIT lines come in ascending order. `--weak`,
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

## Rule

His source, builds and run outputs stay under the ignored `bin/` directory.
Never commit them; publish counts and reproduction commands instead.
