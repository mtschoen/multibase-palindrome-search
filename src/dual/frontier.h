/* Host frontier expansion for the GPU driver: the search tree of one bit length is expanded breadth-first down to
 * a frontier depth, and every frontier node becomes an independent subtree for one GPU thread. Host only.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT). The expansion runs hexdfs
 * (through search_step.h) above the frontier, and frontier_choose_cut mirrors the task cut of hexdfs_mt_once /
 * tp_hexdfs_run_mt in engine/src/search.c: a node entering the cut depth is a task restarted with no shared
 * prefix, and a cut whose task count exceeds the task cap is retried 2 levels shallower.
 */
#ifndef DUAL_FRONTIER_H
#define DUAL_FRONTIER_H

#include <stddef.h>

#include "search_cpu.h"

#ifdef __cplusplus
extern "C" {
#endif

/* One unit of GPU work: a node's frame and its lo. A fresh item (begun 0) is a whole subtree, so
 * search_node_begin is still to run; a resumed item (begun 1) is a node whose children before frame.next_child
 * were already examined. */
typedef struct {
    search_frame frame;
    wide_t lo;
    int depth;
    int begun;
} frontier_item;

typedef struct {
    frontier_item *items;
    size_t count, capacity;
    int depth;                  /* depth of every item after frontier_expand */
} frontier;

/* The cut search_length would end up using, without searching below it: starting at cut (clamped to the depth),
 * count the nodes entering the cut depth and retry 2 levels shallower while that count exceeds task_cap. Sets
 * *complete to 0 when even cut 1 overflows (his TASK CAP EXCEEDED). cut 0 (serial) returns 0. */
int frontier_choose_cut(const length_plan *plan, const search_tables *tables, int cut, int task_cap, int *complete);

/* Expands the root down to a frontier, counting every child examined above it into counters. target_depth >= 0
 * expands to min(target_depth, depth_max - 1); target_depth < 0 expands level by level until the frontier holds
 * at least target_items nodes or reaches depth_max - 1. Leaf children are never examined here. A node entering
 * depth cut gets prefix 0, as in search_length. Returns 0, or 1 when the frontier would exceed max_items (out is
 * then freed). */
int frontier_expand(const length_plan *plan, const search_tables *tables, int cut, int target_depth,
                    size_t target_items, size_t max_items, frontier *out, search_counters *counters);

/* frontier_expand that also records every examined child in audit (when not NULL). */
int frontier_expand_audited(const length_plan *plan, const search_tables *tables, int cut, int target_depth,
                            size_t target_items, size_t max_items, frontier *out, search_counters *counters,
                            search_audit *audit);

void frontier_free(frontier *front);

#ifdef __cplusplus
}
#endif

#endif
