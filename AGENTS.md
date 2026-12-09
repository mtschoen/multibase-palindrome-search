# Project guidance

- Read README.md, docs/RESULTS.md and docs/VERIFICATION.md before claiming a bound.
- Astra's audit is narrated in docs/AUDIT-2026-11-02.md.
- Run `sh build.sh check` for CPU checks and `.\build_cuda.bat check` from
  PowerShell for GPU regressions. Coordinate exclusive GPU use.
- Run `python -B -m unittest experiments.test_exact_pruning experiments.test_exact_pruning_native`
  for exact-search tests. Native tests rebuild the executable; do not run them
  while that executable is searching.
- Dual-lattice search (MuditAtrey's engine, ported; see experiments/dual_lattice/README.md):
  build the pinned reference once with
  `wsl -d Ubuntu-24.04 -- bash experiments/dual_lattice/build_reference.sh`. Tests:
  `python -B -m unittest experiments.dual_lattice.test_parity_cpu experiments.dual_lattice.test_verify_plan experiments.dual_lattice.test_run_lengths`
  (plus the oracle and audit tests listed in that README). `test_parity_cpu` and
  the `PlanTests` and count-neutral classes in `test_verify_plan` launch the WSL
  reference engine; do not run them during a long search or audit.
- `sh build.sh` and `.\build_cuda.bat` overwrite the production binaries
  `bin/tripal_dual_cpu` and `bin\tripal_dual_cuda.exe` that produced the
  completion records. For anything else use `sh build.sh audit` and
  `.\build_cuda.bat audit`, which write only under `bin/dual_lattice/audit`.
  `build_cuda.bat check` needs the plans that `test_parity_cpu` dumps.
- Only completion records written by `run_lengths run` count for a dual-lattice
  bound; the soundness audit is in docs/VERIFICATION.md.
- Python coverage: `python -B -m coverage run --branch --source=experiments.exact_pruning -m unittest experiments.test_exact_pruning`.
  Put `COVERAGE_FILE` under ignored `bin/`. TEST-REPORT.md records the native
  LLVM coverage commands and limits as well.
- Budget-expired or killed groups are incomplete. Count only explicit completion
  records. Sum group counts with arbitrary-precision integers: their aggregate
  can exceed 64 bits even though each supported group fits.
- Keep raw logs, JSONL, profiles and binaries under ignored `bin/`; publish counts
  and reproduction commands. Preserve the rejection proof and independent
  reference comparisons when changing a pruner.
