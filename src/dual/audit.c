/* Host side of the opt-in enumeration audit; see audit.h.
 *
 * Instruments MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): the hexdfs
 * tree of engine/src/search.c as ported in search_step.h. No search logic lives here.
 */
#include "audit.h"

static const char *const outcome_names[DEPTH_OUTCOME_COUNT] = {"descend", "dual", "two_adic", "leaf_reject", "accept"};

void search_audit_print_node(FILE *out, int bits, const node_record *node)
{
    int top = DUAL_WIDE_LIMBS - 1;
    while (top > 0 && node->lo.limb[top] == 0) top--;
    fprintf(out, "node B=%d d=%d lo=%x", bits, node->depth, (unsigned)node->lo.limb[top]);
    for (int limb = top - 1; limb >= 0; limb--) fprintf(out, "%08x", (unsigned)node->lo.limb[limb]);
    fprintf(out, " outcome=%s\n", outcome_names[node->outcome]);
}

void search_audit_observe(search_audit *audit, const length_plan *plan, const search_frame *frame, int depth,
                          int child, const wide_t *lo, int status)
{
    node_record node;
    depth_stats_child_lo(plan, depth, child, lo, &node.lo);
    node.depth = depth + 1;
    node.outcome = depth_stats_outcome(plan, frame, depth, child, status);
    depth_record_observe(&audit->stats.depth[node.depth], node.outcome,
                         depth_stats_hash(plan->bits, node.depth, &node.lo), depth_stats_linear(&node.lo));
    if (audit->node_dump) search_audit_print_node(audit->node_dump, plan->bits, &node);
}

void search_audit_print(FILE *out, const length_plan *plan, int cut_used, const depth_stats *stats)
{
    fprintf(out, "audit B=%d depth_max=%d cut=%d\n", plan->bits, plan->depth_max, cut_used);
    for (int depth = 1; depth <= plan->depth_max; depth++) {
        const depth_record *record = &stats->depth[depth];
        unsigned long long examined = 0;
        for (int outcome = 0; outcome < DEPTH_OUTCOME_COUNT; outcome++) examined += record->outcome[outcome];
        fprintf(out, "depth B=%d d=%d examined=%llu descended=%llu dual=%llu two_adic=%llu leaf_reject=%llu "
                     "accept=%llu hash_xor=%016llx hash_sum=%016llx linear_examined=%016llx linear_descended=%016llx\n",
                plan->bits, depth, examined, (unsigned long long)record->outcome[DEPTH_OUTCOME_DESCEND],
                (unsigned long long)record->outcome[DEPTH_OUTCOME_DUAL],
                (unsigned long long)record->outcome[DEPTH_OUTCOME_TWO_ADIC],
                (unsigned long long)record->outcome[DEPTH_OUTCOME_LEAF_REJECT],
                (unsigned long long)record->outcome[DEPTH_OUTCOME_ACCEPT], (unsigned long long)record->hash_xor,
                (unsigned long long)record->hash_sum, (unsigned long long)record->linear_examined,
                (unsigned long long)record->linear_descended);
    }
}

void search_audit_print_build(FILE *out)
{
    fprintf(out, "build source=%s fault=%d\n", DUAL_SOURCE_IDENTITY_TEXT, DUAL_AUDIT_FAULT);
}

void search_audit_announce_fault(void)
{
    if (DUAL_AUDIT_FAULT == 0) return;
    printf("fault_build fault=%d TEST ONLY: this binary injects an enumeration fault\n", DUAL_AUDIT_FAULT);
    fprintf(stderr, "fault_build fault=%d TEST ONLY: this binary injects an enumeration fault\n", DUAL_AUDIT_FAULT);
    fflush(stdout);
}

void depth_stats_merge(depth_stats *into, const depth_stats *part)
{
    for (int depth = 0; depth < DEPTH_STATS_LEVELS; depth++) depth_record_merge(&into->depth[depth], &part->depth[depth]);
}
