/* Host side of the opt-in enumeration audit (--depth-stats, --dump-nodes): accumulates per-depth records while the
 * CPU driver or the host frontier expansion examines children, and prints them. Host only.
 *
 * Instruments MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): the hexdfs
 * tree of engine/src/search.c as ported in search_step.h. No search logic lives here.
 *
 * Audit flags of both programs (audit_options_parse): --depth-stats; --dump-nodes; --sample-nodes SEED (all digits,
 * below 2^64; implies --dump-nodes); --sample-rates d=s,... (only with --sample-nodes).
 *
 * Output lines (read by experiments/dual_lattice/enumeration_audit.py):
 *   audit B=<b> depth_max=<n> cut=<c>
 *   depth B=<b> d=<d> examined=<n> descended=<n> dual=<n> two_adic=<n> leaf_reject=<n> accept=<n>
 *         hash_xor=<16 hex> hash_sum=<16 hex> linear_examined=<16 hex> linear_descended=<16 hex>
 *   node B=<b> d=<d> lo=<hex> outcome=<descend|dual|two_adic|leaf_reject|accept> [K=<k> window=<i>] [prefix=<p>]
 *         (with --dump-nodes or --sample-nodes; K and window on dual lines, prefix on dual and two_adic lines)
 *   attempt B=<b> cut=<c>       (CPU, --dump-nodes: node lines after the last attempt line belong to the result)
 *   sample-config seed=<s> rates=<d>:<s>,...    (once, with --sample-nodes)
 *   sample B=<b> d=<d> emitted=<n>              (with node lines: per depth, the node lines of credited work)
 *   sample-complete B=<b>                       (after those, only when the length is complete)
 *   audit_mismatch B=<b> d=<d> lo=<hex> ...     (the window recomputation disagrees with the production dual
 *                                               decision; the program then exits 3)
 * On the CPU an attempt whose cut overflowed the task cap is discarded and retried; its node lines are still
 * printed (before the next `attempt` line), and the oracle checks them as discarded decisions. The `sample` counts
 * cover only the final attempt.
 */
#ifndef DUAL_AUDIT_H
#define DUAL_AUDIT_H

#include <stdio.h>

#include "depth_stats.h"

/* TEST ONLY fault injection, set with -DDUAL_AUDIT_FAULT=<n> in audit test builds, never in production builds:
 * 1 drops one frontier subtree, 2 runs one frontier subtree twice, 3 drops one resumed item, 5 replaces one
 * frontier subtree with a copy of another (per-depth counts still balance at the deepest frontier) (GPU driver);
 * 4 skips one child at level 1 (CPU driver); 6 prunes child 0 of every level-1 node although its tests passed
 * (search_step.h, both drivers: the prune oracle must refuse it); 7 perturbs the audit's window recomputation
 * (depth_stats.h, both drivers: the cross-check must report audit_mismatch). The enumeration audit must report 1
 * to 5. A fault build announces
 * itself on every run (search_audit_announce_fault). */
#ifndef DUAL_AUDIT_FAULT
#define DUAL_AUDIT_FAULT 0
#endif

/* Source identity stamped by the audit build targets (-DDUAL_SOURCE_IDENTITY=<hex>, computed by
 * experiments/dual_lattice/source_identity.py over the exact files compiled); "unstamped" otherwise. */
#define DUAL_STRINGIFY_VALUE(value) #value
#define DUAL_STRINGIFY(value) DUAL_STRINGIFY_VALUE(value)
#ifdef DUAL_SOURCE_IDENTITY
#define DUAL_SOURCE_IDENTITY_TEXT DUAL_STRINGIFY(DUAL_SOURCE_IDENTITY)
#else
#define DUAL_SOURCE_IDENTITY_TEXT "unstamped"
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    depth_stats stats;
    FILE *node_dump;            /* node lines go here when not NULL */
    sample_plan sample;         /* which node lines to emit */
    uint64_t mismatches;        /* audit_mismatch lines printed, over every attempt (never reset) */
} search_audit;

/* The audit flags both programs share: --depth-stats, --dump-nodes, --sample-nodes SEED, --sample-rates d=s,... */
typedef struct {
    int depth_stats, dump_nodes, rates_given;
    sample_plan sample;
} audit_options;

void audit_options_init(audit_options *options);

/* Parses one audit flag. Returns 0 when flag is not an audit flag, 1 when it took no value, 2 when it took value,
 * or -1 on a malformed value (a seed must be all digits and fit 64 bits). */
int audit_options_parse(audit_options *options, const char *flag, const char *value);

/* 0 when the flags are consistent; 1 when --sample-rates was given without --sample-nodes. */
int audit_options_check(const audit_options *options);

/* Prints `audit_mismatch B= d= lo= outcome=` to stdout and stderr. */
void search_audit_print_mismatch(int bits, const node_record *node);

/* Records child `child` of the node in `frame` at level `depth` after search_child returned status; lo is the
 * caller's lo after the call and out the child frame search_child wrote. */
void search_audit_observe(search_audit *audit, const length_plan *plan, const search_tables *tables,
                          const search_frame *frame, const search_frame *out, int depth, int child, const wide_t *lo,
                          int status);

/* Parses --sample-rates "d=s,d=s,..." over the defaults (s = 0 for d <= 8, 16 deeper); returns 0, or 1 on error. */
int sample_plan_parse(sample_plan *sample, const char *rates);

/* Default rates: s = 0 for depths up to 8, 16 deeper. */
void sample_plan_defaults(sample_plan *sample);

/* Prints `sample-config seed=<s> rates=<d>:<s>,...` for depths 1..DUAL_MAX_LEVELS. */
void sample_plan_print(FILE *out, const sample_plan *sample);

/* Prints `sample B= d= emitted=` for depths 1..depth_max, then `sample-complete B=` when complete. */
void search_audit_print_samples(FILE *out, const length_plan *plan, const depth_stats *stats, int complete);

/* Prints one node line. */
void search_audit_print_node(FILE *out, int bits, const node_record *node);

/* Prints the audit line and one depth line for every depth 1..depth_max. */
void search_audit_print(FILE *out, const length_plan *plan, int cut_used, const depth_stats *stats);

void depth_stats_merge(depth_stats *into, const depth_stats *part);

/* Prints `build source=<identity> fault=<n>` (the answer to --build-identity). */
void search_audit_print_build(FILE *out);

/* In a fault build, prints `fault_build fault=<n> TEST ONLY` to stdout and stderr; otherwise nothing. */
void search_audit_announce_fault(void);

#ifdef __cplusplus
}
#endif

#endif
