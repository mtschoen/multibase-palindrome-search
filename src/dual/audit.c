/* Host side of the opt-in enumeration audit; see audit.h.
 *
 * Instruments MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): the hexdfs
 * tree of engine/src/search.c as ported in search_step.h. No search logic lives here.
 */
#include <errno.h>
#include <stdlib.h>
#include <string.h>

#include "audit.h"

static const char *const outcome_names[DEPTH_OUTCOME_COUNT] = {"descend", "dual", "two_adic", "leaf_reject", "accept"};

void search_audit_print_node(FILE *out, int bits, const node_record *node)
{
    int top = DUAL_WIDE_LIMBS - 1;
    while (top > 0 && node->lo.limb[top] == 0) top--;
    fprintf(out, "node B=%d d=%d lo=%x", bits, node->depth, (unsigned)node->lo.limb[top]);
    for (int limb = top - 1; limb >= 0; limb--) fprintf(out, "%08x", (unsigned)node->lo.limb[limb]);
    fprintf(out, " outcome=%s", outcome_names[node->outcome]);
    if (node->exponent >= 0) fprintf(out, " K=%d window=%d", node->exponent, node->window);
    if (node->prefix >= 0) fprintf(out, " prefix=%d", node->prefix);
    fprintf(out, "\n");
}

void search_audit_observe(search_audit *audit, const length_plan *plan, const search_tables *tables,
                          const search_frame *frame, const search_frame *out, int depth, int child, const wide_t *lo,
                          int status)
{
    node_record node;
    depth_stats_child_lo(plan, depth, child, lo, &node.lo);
    node.depth = depth + 1;
    node.outcome = depth_stats_outcome(plan, frame, depth, child, status);
    const uint64_t hash = depth_stats_hash(plan->bits, node.depth, &node.lo);
    depth_record *record = &audit->stats.depth[node.depth];
    depth_record_observe(record, node.outcome, hash, depth_stats_linear(&node.lo));
    if (!depth_stats_dual_agrees(plan, tables, frame, depth, child, lo)) {
        record->mismatch++;
        audit->mismatches++;
        node.window = node.exponent = node.prefix = -1;
        search_audit_print_mismatch(plan->bits, &node);
    }
    if (audit->node_dump && depth_stats_sampled(&audit->sample, node.depth, hash)) {
        depth_stats_node_fields(&node, plan, tables, frame, out, depth, child, lo);
        search_audit_print_node(audit->node_dump, plan->bits, &node);
        record->emitted++;
    }
}

void search_audit_print_mismatch(int bits, const node_record *node)
{
    fflush(stdout);
    printf("audit_mismatch ");
    search_audit_print_node(stdout, bits, node);
    fprintf(stderr, "audit_mismatch B=%d d=%d: the window recomputation disagrees with the dual decision\n", bits,
            node->depth);
    fflush(stdout);
}

void audit_options_init(audit_options *options)
{
    memset(options, 0, sizeof *options);
    sample_plan_defaults(&options->sample);
}

int audit_options_parse(audit_options *options, const char *flag, const char *value)
{
    if (!strcmp(flag, "--depth-stats")) {
        options->depth_stats = 1;
        return 1;
    }
    if (!strcmp(flag, "--dump-nodes")) {
        options->depth_stats = options->dump_nodes = 1;
        return 1;
    }
    if (!strcmp(flag, "--sample-nodes")) {
        if (!value || !*value) return -1;
        for (const char *digit = value; *digit; digit++) if (*digit < '0' || *digit > '9') return -1;
        errno = 0;
        const unsigned long long seed = strtoull(value, NULL, 10);
        if (errno == ERANGE) return -1;
        options->sample.enabled = options->depth_stats = options->dump_nodes = 1;
        options->sample.seed = seed;
        return 2;
    }
    if (!strcmp(flag, "--sample-rates")) {
        if (!value || sample_plan_parse(&options->sample, value)) return -1;
        options->rates_given = 1;
        return 2;
    }
    return 0;
}

int audit_options_check(const audit_options *options)
{
    return options->rates_given && !options->sample.enabled;
}

void sample_plan_defaults(sample_plan *sample)
{
    for (int depth = 0; depth < DEPTH_STATS_LEVELS; depth++) sample->shift[depth] = depth <= 8 ? 0 : 16;
}

int sample_plan_parse(sample_plan *sample, const char *rates)
{
    const char *cursor = rates;
    while (*cursor) {
        char *end;
        const long depth = strtol(cursor, &end, 10);
        if (end == cursor || *end != '=' || depth < 1 || depth >= DEPTH_STATS_LEVELS) return 1;
        cursor = end + 1;
        const long shift = strtol(cursor, &end, 10);
        if (end == cursor || shift < 0 || shift > 63 || (*end != ',' && *end != '\0')) return 1;
        sample->shift[depth] = (unsigned char)shift;
        if (*end == ',' && end[1] == '\0') return 1;
        cursor = *end == ',' ? end + 1 : end;
    }
    return 0;
}

void sample_plan_print(FILE *out, const sample_plan *sample)
{
    fprintf(out, "sample-config seed=%llu rates=", (unsigned long long)sample->seed);
    for (int depth = 1; depth < DEPTH_STATS_LEVELS; depth++) {
        fprintf(out, "%s%d:%d", depth > 1 ? "," : "", depth, sample->shift[depth]);
    }
    fprintf(out, "\n");
}

void search_audit_print_samples(FILE *out, const length_plan *plan, const depth_stats *stats, int complete)
{
    for (int depth = 1; depth <= plan->depth_max; depth++) {
        fprintf(out, "sample B=%d d=%d emitted=%llu\n", plan->bits, depth,
                (unsigned long long)stats->depth[depth].emitted);
    }
    if (complete) fprintf(out, "sample-complete B=%d\n", plan->bits);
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
