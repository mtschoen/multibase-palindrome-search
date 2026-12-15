/* Per-length tables and the explicit-stack driver of the CPU reference search.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). Transliterated from hexplan_prepare (ddig, dstr, dlo9, add11),
 * dual_build (the per-digit add residues and the level/exponent rule used by
 * search_dual_eligible), hexdfs_from / tp_hexdfs_run (root state) and the task
 * cut of hexdfs_mt_once / tp_hexdfs_run_mt in engine/src/search.c. Recursion
 * in his hexdfs becomes an explicit stack here so the same loop can run on a
 * GPU thread.
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain strcpy and fopen are fine here */
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "search_cpu.h"

/* Union of the masks of free orbits first assigned deeper than the level: hi - lo after the level. */
static void level_width(const length_plan *plan, int level, wide_t *width)
{
    wide_zero(width);
    for (int index = 0; index < plan->orbit_count; index++) {
        if (plan->orbit_level[index] > level) wide_or(width, &plan->orbit_mask[index]);
    }
}

/* Digits of the width (his ddig); 0 when nothing is left undecided. */
static int width_digit_count(const wide_t *width, char *digits)
{
    if (wide_is_zero(width)) {
        digits[0] = '\0';
        return 0;
    }
    return wide_to_decimal(width, digits);
}

static void decimal_from_digits(decimal_t *decimal, const char *digits, int digit_count)
{
    for (int index = 0; index < DUAL_DECIMAL_CHUNKS; index++) decimal->chunk[index] = 0;
    for (int place = 0; place < digit_count; place++) {
        decimal->chunk[place / 9] += (uint32_t)(digits[digit_count - 1 - place] - '0') * decimal_power_of_ten(place % 9);
    }
    decimal->count = 1;
    for (int index = 0; index < DUAL_DECIMAL_CHUNKS; index++) {
        if (decimal->chunk[index]) decimal->count = index + 1;
    }
}

/* Bits of the orbits first assigned at the level that the viable digit sets (dlo9 / add11 / add source). */
static void first_set_bits(const length_plan *plan, int level, int child, wide_t *bits)
{
    wide_zero(bits);
    for (int index = 0; index < plan->orbit_count; index++) {
        if (plan->orbit_level[index] != level) continue;
        uint32_t overlap = 0;
        for (int limb = 0; limb < DUAL_WIDE_LIMBS; limb++) {
            overlap |= plan->orbit_mask[index].limb[limb] & plan->set_mask[level][child].limb[limb];
        }
        if (overlap) wide_or(bits, &plan->orbit_mask[index]);
    }
}

int search_tables_build(search_tables *tables, const length_plan *plan, const search_options *options)
{
    char digits[DUAL_DECIMAL_CAPACITY];
    memset(tables, 0, sizeof *tables);
    tables->sites = 4 * plan->hex_length;
    tables->word_bits = 64 * ((tables->sites + 63) / 64);
    tables->prune_enabled = options->prune_enabled;
    tables->weak = options->weak;
    tables->offset_enabled = options->offset_enabled;
    tables->mod11_enabled = options->mod11_enabled && !options->offset_enabled;
    if (options->offset_enabled) tables->offset = options->offset;
    tables->root_residue11 = wide_mod_small(&plan->root_lo, 11);
    decimal_t offset_decimal;
    decimal_from_wide(&tables->root_decimal, &plan->root_lo);
    decimal_from_wide(&offset_decimal, &tables->offset);
    decimal_add(&tables->root_decimal, &tables->root_decimal, &offset_decimal);
    wide_from_u64(&tables->power_of_ten[0], 1);
    for (int index = 1; index < DUAL_DECIMAL_DIGITS; index++) {
        tables->power_of_ten[index] = tables->power_of_ten[index - 1];
        wide_multiply_small_add(&tables->power_of_ten[index], 10, 0);
    }
    for (int level = 0; level < plan->depth_max; level++) {
        wide_t width;
        level_width(plan, level, &width);
        const int count = width_digit_count(&width, digits);
        tables->width_digits[level] = count;
        /* 10^count - width, digitwise: nines' complement, then add one */
        for (int index = 0; index < count; index++) digits[index] = (char)('0' + 9 - (digits[index] - '0'));
        for (int index = count - 1; index >= 0; index--) {
            if (digits[index] < '9') {
                digits[index]++;
                break;
            }
            digits[index] = '0';
        }
        decimal_from_digits(&tables->threshold[level], digits, count);
        for (int child = 0; child < plan->viable_count[level]; child++) {
            wide_t bits;
            first_set_bits(plan, level, child, &bits);
            decimal_from_wide(&tables->first_set[level][child], &bits);
            tables->add11[level][child] = wide_mod_small(&bits, 11);
            for (int index = 0; index < plan->dual_level_count; index++) {
                if (plan->dual[index].level != level) continue;
                tables->dual_add[index][child] = search_plain_residue(&plan->dual[index].context, &bits);
            }
        }
    }
    for (int index = 0; index < plan->dual_level_count; index++) {
        tables->dual_offset[index] = search_plain_residue(&plan->dual[index].context, &tables->offset);
    }
    return 0;
}

int search_dual_eligible(const length_plan *plan)
{
    char digits[DUAL_DECIMAL_CAPACITY];
    const int sites = 4 * plan->hex_length;
    wide_t top;
    wide_zero(&top);
    wide_set_bit(&top, sites - 1);
    const int minimum_digits = wide_to_decimal(&top, digits);      /* his dmin: digits of 2^(sites-1) */
    const int deepest = (plan->depth_max < 64 ? plan->depth_max : 64) - 2;
    for (int level = deepest; level >= 1; level--) {
        if (length_plan_undecided(plan, level) < 8) continue;
        wide_t width;
        level_width(plan, level - 1, &width);
        int exponent = minimum_digits - width_digit_count(&width, digits) - 2;
        if (exponent > DUAL_MAX_EXPONENT) exponent = DUAL_MAX_EXPONENT;
        if (exponent >= 2) return 1;
    }
    return 0;
}

int search_plan_load(length_plan *plan, const char *plan_directory)
{
    char path[4096];
    FILE *probe = NULL;
    if (plan_directory) {
        snprintf(path, sizeof path, "%s/%d.plan", plan_directory, plan->bits);
        probe = fopen(path, "r");
    }
    if (probe) {
        fclose(probe);
        if (length_plan_load_dual(plan, path) == 0) return 0;
        fprintf(stderr, "plan %s failed to load or verify\n", path);
        return 2;
    }
    if (!search_dual_eligible(plan)) return 0;
    fprintf(stderr, "B=%d: his engine can build dual levels here; a plan file is required (%s)\n", plan->bits,
            plan_directory ? "not found in --plan-dir" : "give --plan-dir");
    return 2;
}

typedef struct {
    char **text;
    size_t count, capacity;
} hit_list;

static void hit_list_clear(hit_list *list)
{
    for (size_t index = 0; index < list->count; index++) free(list->text[index]);
    list->count = 0;
}

static void hit_list_add(hit_list *list, const char *decimal)
{
    if (list->count == list->capacity) {
        const size_t capacity = list->capacity ? 2 * list->capacity : 64;
        char **grown = realloc(list->text, capacity * sizeof *grown);
        if (!grown) abort();
        list->text = grown;
        list->capacity = capacity;
    }
    char *copy = malloc(strlen(decimal) + 1);
    if (!copy) abort();
    strcpy(copy, decimal);
    list->text[list->count++] = copy;
}

/* One run with a fixed cut; returns 1 when more than task_cap tasks reach the cut (his overflow). audit (or NULL)
 * restarts its per-depth records for the attempt. */
static int search_attempt(const length_plan *plan, const search_tables *tables, int cut, int task_cap,
                          hit_list *hits, search_counters *counters, search_audit *audit)
{
    search_frame frames[DUAL_MAX_LEVELS + 1];
    int chosen[DUAL_MAX_LEVELS];
    char text[DUAL_DECIMAL_DIGITS + 1];
    long tasks = 0;
    wide_t lo = plan->root_lo;
    memset(counters, 0, sizeof *counters);
    if (audit) {
        memset(&audit->stats, 0, sizeof audit->stats);
        if (audit->node_dump) fprintf(audit->node_dump, "attempt B=%d cut=%d\n", plan->bits, cut);
    }
#if DUAL_AUDIT_FAULT == 4
    int fault_spent = 0;            /* TEST ONLY: skip one child at level 1 so the audit has a fault to find */
#endif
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
#if DUAL_AUDIT_FAULT == 4
        if (!fault_spent && depth == 1 && frame->next_child == 1) {
            fault_spent = 1;
            frame->next_child++;
            continue;
        }
#endif
        const int child = frame->next_child++;
        const int status = search_child(plan, tables, frame, depth, child, &lo, &frames[depth + 1], counters);
        if (audit) search_audit_observe(audit, plan, tables, frame, &frames[depth + 1], depth, child, &lo, status);
        if (status == SEARCH_CHILD_HIT) {
            decimal_to_string(&frames[depth + 1].decimal, text);
            hit_list_add(hits, text);
        } else if (status == SEARCH_CHILD_DESCEND) {
            chosen[depth] = child;
            depth++;
            if (depth == cut) {             /* a task: hexdfs_from restarts it with no shared prefix */
                if (tasks <= task_cap) tasks++;     /* saturates at task_cap + 1: any cut up to 64 is safe */
                frames[depth].prefix = 0;
            }
            search_node_begin(plan, tables, &frames[depth], depth, &lo);
        }
    }
    return tasks > task_cap;
}

void search_length(const length_plan *plan, const search_tables *tables, int cut, int task_cap,
                   search_hit_function on_hit, void *hit_context, search_result *result)
{
    search_length_audited(plan, tables, cut, task_cap, on_hit, hit_context, result, NULL);
}

void search_length_audited(const length_plan *plan, const search_tables *tables, int cut, int task_cap,
                           search_hit_function on_hit, void *hit_context, search_result *result, search_audit *audit)
{
    hit_list hits = {NULL, 0, 0};
    memset(result, 0, sizeof *result);
    if (cut > plan->depth_max) cut = plan->depth_max;
    for (int attempt = cut;; attempt -= 2) {
        if (cut > 0 && attempt < 1) attempt = 1;
        hit_list_clear(&hits);
        const int overflow = search_attempt(plan, tables, attempt, task_cap, &hits, &result->counters, audit);
        result->cut_used = attempt;
        result->complete = !overflow;
        if (!overflow || attempt <= 1) break;
    }
    if (result->complete) {
        for (size_t index = 0; index < hits.count; index++) on_hit(hit_context, hits.text[index]);
    }
    hit_list_clear(&hits);
    free(hits.text);
}
