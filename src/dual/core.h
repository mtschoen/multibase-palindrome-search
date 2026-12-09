/* Shared constants and the host/device decoration macro for the dual-lattice
 * search core.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). Constants mirror his engine limits (dual moduli 5^K with K <= 109,
 * at most 128 windows per level); see dual_build in engine/src/search.c.
 *
 * Limb choice: every integer in src/dual uses 32-bit limbs with 64-bit
 * intermediate products. That keeps the same code valid under nvcc device
 * compilation (no unsigned __int128, and 32x32->64 maps to single GPU
 * multiply instructions). Headers in this directory use no libc calls.
 */
#ifndef DUAL_CORE_H
#define DUAL_CORE_H

#include <stdint.h>

#ifdef __CUDACC__
#define DUAL_HD __host__ __device__
#else
#define DUAL_HD
#endif

/* Value width: 16 limbs of 32 bits = 512 bits (hex lengths up to 128). */
#define DUAL_WIDE_LIMBS 16
#define DUAL_MAX_BITS (32 * DUAL_WIDE_LIMBS)
/* Residues modulo 5^K live in 8 limbs = 256 bits; 5^109 < 2^253. */
#define DUAL_RESIDUE_LIMBS 8
#define DUAL_MAX_EXPONENT 109
/* Search levels: nibble pairs, (hex length + 1) / 2, hex length at most 128. */
#define DUAL_MAX_LEVELS 64
/* Most free orbits a 512-bit length can have is 127; leave headroom. */
#define DUAL_MAX_ORBITS 256
/* A plan keeps at most this many dual levels, each at most this many windows. */
#define DUAL_MAX_DUAL_LEVELS 8
#define DUAL_WINDOW_LIMIT 128

#endif
