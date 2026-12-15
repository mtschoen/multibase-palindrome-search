/* Audit-only dump of the per-length plan tables (proof gap 2): for every bit length B in 1..512, what
 * length_plan_build (src/dual/plan.c) and search_tables_build (src/dual/search_cpu.c) computed. Host only, a separate
 * test executable; no production program prints these. experiments/dual_lattice/plan_table_check.py compares every
 * field with values it derives independently in Python.
 *
 * The tables re-derive MuditAtrey's tp_orbits_build, hexplan_prepare and setup_state
 * (https://github.com/MuditAtrey/palindromes-2-10-16, MIT; engine/src/search.c and engine/src/orbits.c).
 *
 * Usage: plan_table_dump [first_bits last_bits]   (default 1 512)
 * Output (wide values in hex without leading zeros, decimal_t values in decimal):
 *   plan B=<b> status=<0|1> hex_length=<L> depth_max=<D> orbits=<n> root_lo=<hex> root_hi=<hex>
 *   orbit B=<b> index=<i> level=<d> mask=<hex>
 *   level B=<b> d=<d> viable=<n> width_digits=<k> threshold=<decimal>
 *   child B=<b> d=<d> index=<i> digit=<0..15> set=<hex> clear=<hex> first_set=<decimal> add11=<n>
 * A length whose build fails prints only its plan line with status=1.
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain printf is fine here */
#endif
#include <stdio.h>
#include <stdlib.h>

#include "../src/dual/search_cpu.h"

static void print_wide(const char *name, const wide_t *value)
{
    int top = DUAL_WIDE_LIMBS - 1;
    while (top > 0 && value->limb[top] == 0) top--;
    printf(" %s=%x", name, value->limb[top]);
    for (int index = top - 1; index >= 0; index--) printf("%08x", value->limb[index]);
}

static void print_decimal(const char *name, const decimal_t *value)
{
    char text[DUAL_DECIMAL_DIGITS + 2];
    decimal_to_string(value, text);
    printf(" %s=%s", name, text);
}

static void dump_length(length_plan *plan, search_tables *tables, int bits)
{
    const search_options options = {1, 1, 0, 0, {{0}}};
    if (length_plan_build(plan, bits)) {
        printf("plan B=%d status=1\n", bits);
        return;
    }
    search_tables_build(tables, plan, &options);
    printf("plan B=%d status=0 hex_length=%d depth_max=%d orbits=%d", bits, plan->hex_length, plan->depth_max,
           plan->orbit_count);
    print_wide("root_lo", &plan->root_lo);
    print_wide("root_hi", &plan->root_hi);
    printf("\n");
    for (int index = 0; index < plan->orbit_count; index++) {
        printf("orbit B=%d index=%d level=%d", bits, index, plan->orbit_level[index]);
        print_wide("mask", &plan->orbit_mask[index]);
        printf("\n");
    }
    for (int level = 0; level < plan->depth_max; level++) {
        printf("level B=%d d=%d viable=%d width_digits=%d", bits, level, plan->viable_count[level],
               tables->width_digits[level]);
        print_decimal("threshold", &tables->threshold[level]);
        printf("\n");
        for (int child = 0; child < plan->viable_count[level]; child++) {
            printf("child B=%d d=%d index=%d digit=%d", bits, level, child, plan->viable_digit[level][child]);
            print_wide("set", &plan->set_mask[level][child]);
            print_wide("clear", &plan->clear_mask[level][child]);
            print_decimal("first_set", &tables->first_set[level][child]);
            printf(" add11=%u\n", (unsigned)tables->add11[level][child]);
        }
    }
}

int main(int argument_count, char **arguments)
{
    int first = 1, last = DUAL_MAX_BITS;
    if (argument_count == 3) {
        first = atoi(arguments[1]);
        last = atoi(arguments[2]);
    } else if (argument_count != 1) {
        fprintf(stderr, "usage: %s [first_bits last_bits]\n", arguments[0]);
        return 2;
    }
    if (first < 1 || last > DUAL_MAX_BITS || first > last) {
        fprintf(stderr, "bit lengths must satisfy 1 <= first <= last <= %d\n", DUAL_MAX_BITS);
        return 2;
    }
    length_plan *plan = malloc(sizeof *plan);
    search_tables *tables = malloc(sizeof *tables);
    if (!plan || !tables) return 2;
    for (int bits = first; bits <= last; bits++) dump_length(plan, tables, bits);
    free(plan);
    free(tables);
    return 0;
}
