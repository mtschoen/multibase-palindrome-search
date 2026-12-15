# Dual-lattice plan format

A plan holds the dual-lattice windows that MuditAtrey's
[palindromes-2-10-16](https://github.com/MuditAtrey/palindromes-2-10-16) (MIT,
pinned `c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21`) builds for one bit length
(function `dual_build`). `reference_plan_dump.patch` makes his engine write it:

    TP_DUAL=1 TP_PLANDUMP=<path> tripal hexdfs --hex-from H --hex-to H --r5 0 --threads 2

A `%d` in the path becomes the bit length, so one run over a hex length writes
one plan per bit length. Plans live under ignored `bin/dual_lattice/plans/`.
The dump is written only when `dual_build` builds the certificates; a call that hits his one-entry cache (same
site count, orbit hash and `K` as the previous build in that process) writes no file, so a missing plan after a run
means that bit length reused the cached build.

Text, one key per line, integers in decimal:

    bits B
    hex_length L
    depth_max D
    reference_sha <sha>
    flint_version <v>
    level d                 (repeated per kept dual level, ascending d)
    modulus_exponent K
    undecided u
    window lambda negabs span    (nt lines, tightest span first)
    end

- `L = ceil(B / 4)`, `D = (L + 1) / 2`.
- Modulus is `N = 5^K`. `lambda` is the plain multiplier in `[0, N)`, not his
  Montgomery form `lamM`.
- `u` is the number of free orbits first assigned deeper than `d`.
- For orbit masks `M_c` over those `u` orbits, `v_c = lambda * M_c mod N`
  centred into `(-N/2, N/2]`; `neg`/`pos` are the sums of the negative/positive
  `v_c`. `negabs = (-neg) mod N` and `span = pos - neg`, and `span < N`.
- Only the final kept levels appear (at most 8, the shallowest, with `nt > 0`),
  at most 128 windows each. A length where he builds no certificate has the
  header followed directly by `end`.

`python -B -m experiments.dual_lattice.verify_plan <plan>` re-derives every
window from the orbit construction in `orbits.py`, without using his code.
