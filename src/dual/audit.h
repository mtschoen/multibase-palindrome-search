/* Host side of the opt-in enumeration audit (--depth-stats, --dump-nodes): accumulates per-depth records while the
 * CPU driver or the host frontier expansion examines children, and prints them. Host only.
 *
 * Instruments MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): the hexdfs
 * tree of engine/src/search.c as ported in search_step.h. No search logic lives here.
 *
 * Output lines (read by experiments/dual_lattice/enumeration_audit.py):
 *   audit B=<b> depth_max=<n> cut=<c>
 *   depth B=<b> d=<d> examined=<n> descended=<n> dual=<n> two_adic=<n> leaf_reject=<n> accept=<n>
 *         hash_xor=<16 hex> hash_sum=<16 hex> linear_examined=<16 hex> linear_descended=<16 hex>
 *   node B=<b> d=<d> lo=<hex> outcome=<descend|dual|two_adic|leaf_reject|accept>      (with --dump-nodes)
 *   attempt B=<b> cut=<c>       (CPU, --dump-nodes: node lines after the last attempt line belong to the result)
 */
#ifndef DUAL_AUDIT_H
#define DUAL_AUDIT_H

#include <stdio.h>

#include "depth_stats.h"

/* TEST ONLY fault injection, set with -DDUAL_AUDIT_FAULT=<n> in audit test builds, never in production builds:
 * 1 drops one frontier subtree, 2 runs one frontier subtree twice, 3 drops one resumed item, 5 replaces one
 * frontier subtree with a copy of another (per-depth counts still balance at the deepest frontier) (GPU driver);
 * 4 skips one child at level 1 (CPU driver). The enumeration audit must report each. A fault build announces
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
} search_audit;

/* Records child `child` of the node in `frame` at level `depth` after search_child returned status; lo is the
 * caller's lo after the call. */
void search_audit_observe(search_audit *audit, const length_plan *plan, const search_frame *frame, int depth,
                          int child, const wide_t *lo, int status);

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
