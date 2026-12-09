/* Per-depth audit counters of the dual-lattice search (enumeration conservation check, opt-in --depth-stats).
 * Device-safe: no libc, no 128-bit types.
 *
 * Instruments the search tree of MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT): the tree hexdfs walks in engine/src/search.c, as ported in search_step.h (search_child, dual_pass,
 * dual_pass_child). This file adds no search logic; it only classifies the outcome search_child already decided.
 *
 * Depth convention: the root is depth 0 and is not a node; a child examined at level d is a node at depth d + 1,
 * so depths run 1..depth_max and nodes at depth depth_max are leaves.
 *
 * Node identity: the node's partial value lo (the forced orbit plus every free orbit set to 1 at levels above it),
 * which determines the hex digits fixed at both ends. Two fingerprints per depth, both easy to recompute in Python
 * (experiments/dual_lattice/enumeration_tree.py):
 *   hash   state = mix(bits * 2^32 + depth); for word k = 0..7 (lo's little-endian 64-bit words):
 *          state = mix(state XOR word_k); the per-depth fingerprint is the XOR and the sum mod 2^64 of state.
 *          mix is splitmix64: z += 0x9e3779b97f4a7c15; z = (z ^ z>>30) * 0xbf58476d1ce4e5b9;
 *          z = (z ^ z>>27) * 0x94d049bb133111eb; z ^ z>>31.
 *   linear phi(lo) = sum over lo's 32-bit limbs i = 0..15 of limb_i * (mix(i) | 1) mod 2^64. A child's lo is its
 *          parent's lo plus bits disjoint from it, so no limb carries and phi(child) = phi(parent) + phi(added bits):
 *          the checker can predict the sum over a depth from the sum over the depth above.
 */
#ifndef DUAL_DEPTH_STATS_H
#define DUAL_DEPTH_STATS_H

#include "search_step.h"

#define DEPTH_STATS_LEVELS (DUAL_MAX_LEVELS + 1)

enum {
    DEPTH_OUTCOME_DESCEND = 0,      /* unpruned inner node: its children are examined */
    DEPTH_OUTCOME_DUAL = 1,         /* rejected by the dual window test (decided at the parent) */
    DEPTH_OUTCOME_TWO_ADIC = 2,     /* rejected by the 2-adic common-prefix test */
    DEPTH_OUTCOME_LEAF_REJECT = 3,  /* leaf failing the mod 11 sieve or the decimal palindrome check */
    DEPTH_OUTCOME_ACCEPT = 4,       /* leaf that is a hit */
    DEPTH_OUTCOME_COUNT = 5
};

typedef struct {
    uint64_t outcome[DEPTH_OUTCOME_COUNT];  /* examined nodes by outcome; their sum is the examined count */
    uint64_t hash_xor, hash_sum;            /* over examined nodes */
    uint64_t linear_examined, linear_descended;
} depth_record;

typedef struct {
    depth_record depth[DEPTH_STATS_LEVELS];
} depth_stats;

/* One examined node, for --dump-nodes. */
typedef struct {
    wide_t lo;
    int depth, outcome;
} node_record;

DUAL_HD static inline uint64_t depth_stats_mix(uint64_t value)
{
    value += 0x9e3779b97f4a7c15ull;
    value = (value ^ (value >> 30)) * 0xbf58476d1ce4e5b9ull;
    value = (value ^ (value >> 27)) * 0x94d049bb133111ebull;
    return value ^ (value >> 31);
}

DUAL_HD static inline uint64_t depth_stats_hash(int bits, int depth, const wide_t *lo)
{
    uint64_t state = depth_stats_mix(((uint64_t)(uint32_t)bits << 32) | (uint32_t)depth);
    for (int word = 0; word < DUAL_WIDE_LIMBS / 2; word++) {
        const uint64_t value = (uint64_t)lo->limb[2 * word] | ((uint64_t)lo->limb[2 * word + 1] << 32);
        state = depth_stats_mix(state ^ value);
    }
    return state;
}

DUAL_HD static inline uint64_t depth_stats_linear(const wide_t *lo)
{
    uint64_t sum = 0;
    for (int limb = 0; limb < DUAL_WIDE_LIMBS; limb++) {
        sum += (uint64_t)lo->limb[limb] * (depth_stats_mix((uint64_t)limb) | 1ull);
    }
    return sum;
}

/* Outcome of child `child` of the node in `frame` at level `depth`, given search_child's status. Reads only what
 * search_child read: the dual decision stored in the frame and whether the level is the last one. */
DUAL_HD static inline int depth_stats_outcome(const length_plan *plan, const search_frame *frame, int depth, int child,
                                              int status)
{
    if (status == SEARCH_CHILD_DESCEND) return DEPTH_OUTCOME_DESCEND;
    if (status == SEARCH_CHILD_HIT) return DEPTH_OUTCOME_ACCEPT;
    if (frame->dual_active && !frame->dual_ok[child]) return DEPTH_OUTCOME_DUAL;
    return depth == plan->depth_max - 1 ? DEPTH_OUTCOME_LEAF_REJECT : DEPTH_OUTCOME_TWO_ADIC;
}

/* The child's lo after search_child returned: lo already holds the child's bits on DESCEND and the parent's
 * otherwise (at level 0 the undo may also have cleared the forced orbit, which every level-0 set mask contains). */
DUAL_HD static inline void depth_stats_child_lo(const length_plan *plan, int depth, int child, const wide_t *lo,
                                                wide_t *child_lo)
{
    *child_lo = *lo;
    wide_or(child_lo, &plan->set_mask[depth][child]);
}

/* Adds one examined node to a depth record (not atomic). */
DUAL_HD static inline void depth_record_observe(depth_record *record, int outcome, uint64_t hash, uint64_t linear)
{
    record->outcome[outcome]++;
    record->hash_xor ^= hash;
    record->hash_sum += hash;
    record->linear_examined += linear;
    if (outcome == DEPTH_OUTCOME_DESCEND) record->linear_descended += linear;
}

DUAL_HD static inline void depth_record_merge(depth_record *into, const depth_record *part)
{
    for (int outcome = 0; outcome < DEPTH_OUTCOME_COUNT; outcome++) into->outcome[outcome] += part->outcome[outcome];
    into->hash_xor ^= part->hash_xor;
    into->hash_sum += part->hash_sum;
    into->linear_examined += part->linear_examined;
    into->linear_descended += part->linear_descended;
}

#endif
