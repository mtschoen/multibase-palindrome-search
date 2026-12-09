/* Per-bit-length search plan: orbits, viable hex digits per level, set/clear
 * masks, the root lo/hi interval and the dual-lattice windows. Host only.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). length_plan_build re-derives, from the orbit definition, what his
 * tp_orbits_build, hexplan_levels and hexplan_prepare compute (viable digits,
 * set and clear masks, setup_state's lo/hi). length_plan_load_dual reads the
 * windows his dual_build produced (dumped in the format of
 * experiments/dual_lattice/plan_format.md) and re-verifies every one against
 * the orbit masks.
 */
#ifndef DUAL_PLAN_H
#define DUAL_PLAN_H

#include "montgomery.h"

typedef struct {
    int level;                          /* hex-digit level d of the certificate */
    int exponent;                       /* modulus is 5^exponent */
    int undecided;                      /* free orbits first assigned deeper than level */
    int window_count;
    montgomery_context context;
    residue_t lambda_form[DUAL_WINDOW_LIMIT];   /* lambda in Montgomery form (his lamM) */
    residue_t negabs[DUAL_WINDOW_LIMIT];        /* plain, in [0, N) */
    residue_t span[DUAL_WINDOW_LIMIT];          /* plain, below N, tightest first */
} dual_level;

typedef struct {
    int bits;
    int hex_length;
    int depth_max;                      /* (hex_length + 1) / 2 levels decide the digits */
    int orbit_count;                    /* free orbits, ordered by lowest site */
    wide_t orbit_mask[DUAL_MAX_ORBITS];
    int orbit_level[DUAL_MAX_ORBITS];   /* min over sites of min(digit, hex_length-1-digit) */
    int viable_count[DUAL_MAX_LEVELS];
    int viable_digit[DUAL_MAX_LEVELS][16];
    wide_t set_mask[DUAL_MAX_LEVELS][16];     /* indexed by viable index, not digit value */
    wide_t clear_mask[DUAL_MAX_LEVELS][16];
    wide_t root_lo;                     /* forced-one sites */
    wide_t root_hi;                     /* all sites below bits */
    int dual_level_count;
    dual_level dual[DUAL_MAX_DUAL_LEVELS];
    int dual_index[DUAL_MAX_LEVELS];    /* level -> index into dual, or -1 */
} length_plan;

#ifdef __cplusplus
extern "C" {
#endif

/* Returns 0, or non-zero when bits is outside 1..512 or the top bit shares an
 * orbit with a forced-zero site (no palindrome of that length exists). */
int length_plan_build(length_plan *plan, int bits);

/* Free orbits first assigned at a level deeper than the given one. */
int length_plan_undecided(const length_plan *plan, int level);

/* Parses a plan file for plan->bits and re-verifies each window. Returns 0, or
 * non-zero on any format or verification error. On failure the dual levels of
 * the plan are cleared. */
int length_plan_load_dual(length_plan *plan, const char *plan_path);

#ifdef __cplusplus
}
#endif

#endif
