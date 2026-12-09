/* Single-threaded CPU reference search over one bit length. Host only.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT): the driver mirrors hexdfs_from, tp_hexdfs_run and the task cut of
 * hexdfs_mt_once / tp_hexdfs_run_mt in engine/src/search.c; the per-length
 * tables mirror hexplan_prepare (ddig, dstr, dlo9, add11) and dual_build (add).
 */
#ifndef DUAL_SEARCH_CPU_H
#define DUAL_SEARCH_CPU_H

#include "audit.h"
#include "search_step.h"

/* His hexdfs default cut (main.c) and task array size (TP_CAP). */
#define SEARCH_DEFAULT_CUT 12
#define SEARCH_DEFAULT_TASK_CAP 65536

typedef struct {
    int prune_enabled;
    int mod11_enabled;          /* TEST ONLY when 0 (--no-mod11, his TP_NOMOD11) */
    int weak;
    int offset_enabled;
    wide_t offset;
} search_options;

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*search_hit_function)(void *context, const char *decimal);

typedef struct {
    search_counters counters;
    int complete;               /* 0 when even cut 1 overflows the task cap (his TASK CAP EXCEEDED) */
    int cut_used;               /* 0: serial semantics */
} search_result;

/* Reads <plan_directory>/<bits>.plan into the plan when present (plan_directory may be NULL). Returns 0, or 2 after
 * printing why the length cannot run: the file fails to load or verify, or it is missing for a length where
 * search_dual_eligible says his engine can build dual levels. */
int search_plan_load(length_plan *plan, const char *plan_directory);

/* Fills the tables for a plan built by length_plan_build (dual levels loaded or not). Returns 0. */
int search_tables_build(search_tables *tables, const length_plan *plan, const search_options *options);

/* 1 when his dual_build could keep a dual level for this length: some level d in 1..depth_max-2 has at least 8
 * undecided orbits and modulus exponent K = digits(2^(sites-1)) - ddig[d-1] - 2 of at least 2. Such a length needs
 * its plan file. */
int search_dual_eligible(const length_plan *plan);

/* Searches one bit length. cut > 0 mirrors his threaded run (--threads >= 2 --cut cut): a task starts below the
 * cut with no shared prefix, and a cut whose task count exceeds task_cap is retried 2 levels shallower. cut == 0
 * is his single-threaded run. Hits of the final attempt go to on_hit in search order. */
void search_length(const length_plan *plan, const search_tables *tables, int cut, int task_cap,
                   search_hit_function on_hit, void *hit_context, search_result *result);

/* search_length that also fills audit (per-depth records of the final attempt, node lines) when it is not NULL. */
void search_length_audited(const length_plan *plan, const search_tables *tables, int cut, int task_cap,
                           search_hit_function on_hit, void *hit_context, search_result *result, search_audit *audit);

#ifdef __cplusplus
}
#endif

#endif
