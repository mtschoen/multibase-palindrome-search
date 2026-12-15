/* Host frontier expansion and task-cut choice for the GPU driver.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT). Above the frontier this runs
 * hexdfs's per-node step (search_node_begin and search_child from search_step.h); frontier_choose_cut mirrors the
 * task cut and its overflow retry in hexdfs_mt_once / tp_hexdfs_run_mt (engine/src/search.c), as search_length
 * in search_cpu.c does.
 */
#include <stdlib.h>
#include <string.h>

#include "frontier.h"

/* Nodes entering depth cut, counted by a search truncated there; stops once the count exceeds limit. */
static long count_tasks(const length_plan *plan, const search_tables *tables, int cut, long limit)
{
    search_frame frames[DUAL_MAX_LEVELS + 1];
    int chosen[DUAL_MAX_LEVELS];
    search_counters scratch;
    long tasks = 0;
    if (cut <= 0) return 0;
    wide_t lo = plan->root_lo;
    memset(&scratch, 0, sizeof scratch);
    frames[0].decimal = tables->root_decimal;
    frames[0].residue11 = tables->root_residue11;
    frames[0].prefix = 0;
    search_node_begin(plan, tables, &frames[0], 0, &lo);
    int depth = 0;
    for (;;) {
        search_frame *frame = &frames[depth];
        if (frame->next_child >= plan->viable_count[depth]) {
            if (depth == 0) break;
            depth--;
            search_undo_child(plan, depth, chosen[depth], &lo);
            continue;
        }
        const int child = frame->next_child++;
        const int status = search_child(plan, tables, frame, depth, child, &lo, &frames[depth + 1], &scratch);
        if (status != SEARCH_CHILD_DESCEND) continue;
        if (depth + 1 == cut) {
            search_undo_child(plan, depth, child, &lo);
            if (++tasks > limit) return tasks;
            continue;
        }
        chosen[depth] = child;
        depth++;
        search_node_begin(plan, tables, &frames[depth], depth, &lo);
    }
    return tasks;
}

int frontier_choose_cut(const length_plan *plan, const search_tables *tables, int cut, int task_cap, int *complete)
{
    if (cut > plan->depth_max) cut = plan->depth_max;
    for (int attempt = cut;; attempt -= 2) {
        if (cut > 0 && attempt < 1) attempt = 1;
        const int overflow = count_tasks(plan, tables, attempt, task_cap) > task_cap;
        *complete = !overflow;
        if (!overflow || attempt <= 1) return attempt;
    }
}

static int frontier_push(frontier *front, const search_frame *frame, const wide_t *lo, size_t max_items)
{
    if (front->count == front->capacity) {
        if (front->capacity >= max_items) return 1;
        size_t capacity = front->capacity ? 2 * front->capacity : 64;
        if (capacity > max_items) capacity = max_items;
        frontier_item *grown = realloc(front->items, capacity * sizeof *grown);
        if (!grown) abort();
        front->items = grown;
        front->capacity = capacity;
    }
    front->items[front->count].frame = *frame;
    front->items[front->count].lo = *lo;
    front->items[front->count].depth = front->depth;
    front->items[front->count].begun = 0;
    front->count++;
    return 0;
}

void frontier_free(frontier *front)
{
    free(front->items);
    memset(front, 0, sizeof *front);
}

int frontier_expand(const length_plan *plan, const search_tables *tables, int cut, int target_depth,
                    size_t target_items, size_t max_items, frontier *out, search_counters *counters)
{
    return frontier_expand_audited(plan, tables, cut, target_depth, target_items, max_items, out, counters, NULL);
}

int frontier_expand_audited(const length_plan *plan, const search_tables *tables, int cut, int target_depth,
                            size_t target_items, size_t max_items, frontier *out, search_counters *counters,
                            search_audit *audit)
{
    const int deepest = plan->depth_max - 1;    /* children of a frontier node at this depth are leaves */
    const int depth_limit = target_depth >= 0 && target_depth < deepest ? target_depth : deepest;
    search_frame root;
    memset(out, 0, sizeof *out);
    memset(&root, 0, sizeof root);
    root.decimal = tables->root_decimal;
    root.residue11 = tables->root_residue11;
    if (frontier_push(out, &root, &plan->root_lo, max_items)) return 1;
    while (out->depth < depth_limit && (target_depth >= 0 || out->count < target_items)) {
        const int depth = out->depth;
        frontier next;
        memset(&next, 0, sizeof next);
        next.depth = depth + 1;
        for (size_t index = 0; index < out->count; index++) {
            search_frame frame = out->items[index].frame;
            search_frame child_frame;
            search_node_begin(plan, tables, &frame, depth, &out->items[index].lo);
            for (int child = 0; child < plan->viable_count[depth]; child++) {
                wide_t lo = out->items[index].lo;
                memset(&child_frame, 0, sizeof child_frame);   /* byte-deterministic items: no stale sibling bytes */
                const int status = search_child(plan, tables, &frame, depth, child, &lo, &child_frame, counters);
                if (audit) search_audit_observe(audit, plan, tables, &frame, &child_frame, depth, child, &lo, status);
                if (status != SEARCH_CHILD_DESCEND) continue;
                if (depth + 1 == cut) child_frame.prefix = 0;  /* a task: hexdfs_from restarts it with no prefix */
                if (frontier_push(&next, &child_frame, &lo, max_items)) {
                    frontier_free(&next);
                    frontier_free(out);
                    return 1;
                }
            }
        }
        frontier_free(out);
        *out = next;
        if (out->count == 0) break;
    }
    return 0;
}
