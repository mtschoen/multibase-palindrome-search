/* Orbit construction and viable-digit tables. Method from MuditAtrey,
 * https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): tp_orbits_build,
 * hexplan_levels, hex_implications and hexplan_prepare in engine/src/search.c
 * and engine/src/orbits.c, re-derived here (not copied).
 * The dual plan loader lives in plan_load.c.
 */
#include "plan.h"

#define SITE_LIMIT DUAL_MAX_BITS

static int find_root(int *parent, int site)
{
    while (parent[site] != site) {
        parent[site] = parent[parent[site]];
        site = parent[site];
    }
    return site;
}

static void union_sites(int *parent, int first, int second)
{
    const int root_first = find_root(parent, first);
    const int root_second = find_root(parent, second);
    if (root_first != root_second) parent[root_first > root_second ? root_first : root_second] =
        root_first < root_second ? root_first : root_second;
}

static int force_value(signed char *forced, int root, int value)
{
    if (forced[root] >= 0 && forced[root] != value) return 1;
    forced[root] = (signed char)value;
    return 0;
}

int length_plan_undecided(const length_plan *plan, int level)
{
    int count = 0;
    for (int index = 0; index < plan->orbit_count; index++) count += plan->orbit_level[index] > level;
    return count;
}

/* Fills viable digits and set/clear masks for one level (hexplan_prepare's digit loop). */
static void build_level(length_plan *plan, int level, const int *root_of, const signed char *forced,
                        const wide_t *mask_of_root)
{
    int viable = 0;
    for (int digit = 0; digit < 16; digit++) {
        int orbit_root[4], orbit_value[4], orbit_total = 0, acceptable = 1;
        for (int bit = 0; bit < 4 && acceptable; bit++) {
            const int root = root_of[4 * level + bit];
            const int value = (digit >> bit) & 1;
            int known = 0;
            for (int other = 0; other < orbit_total; other++) {
                if (orbit_root[other] != root) continue;
                known = 1;
                if (orbit_value[other] != value) acceptable = 0;
            }
            if (!known) {
                orbit_root[orbit_total] = root;
                orbit_value[orbit_total++] = value;
            }
            if (forced[root] >= 0 && forced[root] != value) acceptable = 0;
        }
        if (!acceptable) continue;
        wide_zero(&plan->set_mask[level][viable]);
        wide_zero(&plan->clear_mask[level][viable]);
        for (int index = 0; index < orbit_total; index++) {
            wide_t *target = orbit_value[index] ? &plan->set_mask[level][viable] : &plan->clear_mask[level][viable];
            wide_or(target, &mask_of_root[orbit_root[index]]);
        }
        plan->viable_digit[level][viable++] = digit;
    }
    plan->viable_count[level] = viable;
}

int length_plan_build(length_plan *plan, int bits)
{
    if (bits < 1 || bits > DUAL_MAX_BITS) return 1;
    const int length = (bits + 3) / 4;
    const int sites = 4 * length;
    int parent[SITE_LIMIT], root_of[SITE_LIMIT], level_of_root[SITE_LIMIT];
    signed char forced[SITE_LIMIT];
    static wide_t mask_of_root[SITE_LIMIT];     /* single-threaded host code; avoids a 32 KB stack frame */
    plan->bits = bits;
    plan->hex_length = length;
    plan->depth_max = (length + 1) / 2;
    plan->orbit_count = 0;
    plan->dual_level_count = 0;
    for (int level = 0; level < DUAL_MAX_LEVELS; level++) {
        plan->dual_index[level] = -1;
        plan->viable_count[level] = 0;
    }
    for (int site = 0; site < sites; site++) parent[site] = site;
    for (int site = 0; site < sites; site++) union_sites(parent, site, 4 * (length - 1 - site / 4) + site % 4);
    for (int site = 0; site < bits; site++) union_sites(parent, site, bits - 1 - site);
    for (int site = 0; site < sites; site++) {
        root_of[site] = find_root(parent, site);
        forced[site] = -1;
        level_of_root[site] = DUAL_MAX_LEVELS;
        wide_zero(&mask_of_root[site]);
    }
    for (int site = 0; site < sites; site++) {
        const int root = root_of[site];
        const int digit = site / 4;
        const int level = digit < length - 1 - digit ? digit : length - 1 - digit;
        wide_set_bit(&mask_of_root[root], site);
        if (level < level_of_root[root]) level_of_root[root] = level;
    }
    if (force_value(forced, root_of[bits - 1], 1)) return 1;
    for (int site = bits; site < sites; site++) {
        if (force_value(forced, root_of[site], 0)) return 1;
    }
    wide_zero(&plan->root_lo);
    wide_zero(&plan->root_hi);
    for (int site = 0; site < sites; site++) {
        const int root = root_of[site];
        if (site < bits) wide_set_bit(&plan->root_hi, site);
        if (forced[root] == 1) wide_set_bit(&plan->root_lo, site);
        if (root != site || forced[root] >= 0) continue;
        if (plan->orbit_count >= DUAL_MAX_ORBITS) return 1;
        plan->orbit_mask[plan->orbit_count] = mask_of_root[root];
        plan->orbit_level[plan->orbit_count++] = level_of_root[root];
    }
    for (int level = 0; level < plan->depth_max; level++) {
        build_level(plan, level, root_of, forced, mask_of_root);
    }
    return 0;
}
