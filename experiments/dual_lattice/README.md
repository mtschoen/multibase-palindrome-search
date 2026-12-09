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

## Rule

His source, builds and run outputs stay under the ignored `bin/` directory.
Never commit them; publish counts and reproduction commands instead.
