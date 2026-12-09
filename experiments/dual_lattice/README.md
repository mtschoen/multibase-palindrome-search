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
counts and hits with the patched reference build (about 2 minutes).

Mirrored quirk: his mod 11 leaf sieve takes the decimal length from
`dec_digits_of`, which returns the digit count of 2^(bits-1). For a value with
one digit more, the sieve applies the even-length rule to the wrong length.

## Rule

His source, builds and run outputs stay under the ignored `bin/` directory.
Never commit them; publish counts and reproduction commands instead.
