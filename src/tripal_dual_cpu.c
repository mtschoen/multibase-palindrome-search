/* tripal_dual_cpu: CPU reference of the certified search for numbers
 * palindromic in bases 2, 10 and 16, one line per bit length.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT): the counts mirror his `tripal hexdfs` (cmd_hexdfs in engine/src/main.c
 * driving hexdfs in engine/src/search.c) run as
 *   TP_DUAL=1 tripal hexdfs --hex-from F --hex-to T --r5 0 --threads 2
 * with the dual windows his dual_build produced, read from plan files.
 *
 * Usage: tripal_dual_cpu <hex_from> <hex_to> [--plan-dir DIR] [--weak J]
 *        [--offset c] [--no-prune] [--no-mod11] [--cut C] [--task-cap N] [--diagnostics]
 *        [--depth-stats] [--dump-nodes]
 *
 *   --plan-dir DIR  read DIR/<bits>.plan (experiments/dual_lattice/plan_format.md);
 *                   a length where his engine can build dual levels needs one
 *   --cut C         his task cut (default 12, as with --threads >= 2); 0 is his
 *                   single-threaded run
 *   --task-cap N    his task array size (TP_CAP, default 65536)
 *   --weak J, --offset c, --no-prune, --no-mod11   TEST ONLY: weak palindromes
 *                   (TP_WEAKPAL), planted offset (TP_OFFSET), no 2-adic or dual
 *                   test, no mod 11 leaf sieve (TP_NOMOD11)
 *   --diagnostics   also print `straddle B=<b> nodes=<n>`
 *   --depth-stats   also print the per-depth audit records of src/dual/audit.h after each length line
 *   --dump-nodes    also print one `node` line per examined child (small lengths only; implies --depth-stats)
 *   --sample-nodes SEED   print only a sample of node lines (implies --dump-nodes): node depth d is kept with
 *                   probability 2^-s(d), decided by (SEED, B, d, lo) alone (src/dual/depth_stats.h)
 *   --sample-rates d=s,...   s per depth (0..63; default 0 for d <= 8, 16 deeper)
 *   tripal_dual_cpu --build-identity   print `build source=<identity> fault=<n>` and exit (src/dual/audit.h)
 *
 * Output per bit length: HIT <decimal> lines, then
 *   length B=<b> nodes=<n> prunes=<p> leaves=<l> hits=<comma list> complete=<0|1> cut=<c> frontier_depth=0
 *          frontier_total=1 certified=<0|1>
 * cut is the task cut the counts used. The CPU searches the whole tree from the root, one subtree at depth 0 and
 * never sharded, hence the fixed frontier fields; certified as in tripal_dual_cuda.
 * Exit status 0, or 2 on a usage, plan or incomplete-length error, or 3 when an audit run printed audit_mismatch.
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain fopen/snprintf are fine here */
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dual/search_cpu.h"

typedef struct {
    int first;                  /* the comma list is still empty */
    char *list;
    size_t length, capacity;
} hit_printer;

static void print_hit(void *context, const char *decimal)
{
    hit_printer *printer = context;
    const size_t needed = printer->length + strlen(decimal) + 2;
    if (needed > printer->capacity) {
        size_t capacity = printer->capacity ? printer->capacity : 256;
        while (capacity < needed) capacity *= 2;
        char *grown = realloc(printer->list, capacity);
        if (!grown) abort();
        printer->list = grown;
        printer->capacity = capacity;
    }
    printf("HIT %s\n", decimal);
    if (!printer->first) printer->list[printer->length++] = ',';
    strcpy(printer->list + printer->length, decimal);
    printer->length += strlen(decimal);
    printer->first = 0;
}

static int parse_count(const char *text, long minimum, long maximum, long *value)
{
    char *end;
    if (text[0] < '0' || text[0] > '9') return 1;
    *value = strtol(text, &end, 10);
    return *end != '\0' || *value < minimum || *value > maximum;
}

static int usage(void)
{
    fprintf(stderr, "usage: tripal_dual_cpu <hex_from> <hex_to> [--plan-dir DIR] [--weak J] [--offset c] "
                    "[--no-prune] [--no-mod11] [--cut C] [--task-cap N] [--diagnostics] [--depth-stats] "
                    "[--dump-nodes] [--sample-nodes SEED] [--sample-rates d=s,...]\n");
    return 2;
}

int main(int argc, char **argv)
{
    long hex_from, hex_to, cut = SEARCH_DEFAULT_CUT, task_cap = SEARCH_DEFAULT_TASK_CAP, weak = 0;
    const char *plan_directory = NULL;
    int diagnostics = 0;
    search_options options = {1, 1, 0, 0, {{0}}};
    audit_options audit_flags;
    audit_options_init(&audit_flags);
    search_audit_announce_fault();
    if (argc == 2 && !strcmp(argv[1], "--build-identity")) {
        search_audit_print_build(stdout);
        return 0;
    }
    if (argc < 3 || parse_count(argv[1], 1, DUAL_MAX_BITS / 4, &hex_from)
        || parse_count(argv[2], hex_from, DUAL_MAX_BITS / 4, &hex_to)) return usage();
    for (int index = 3; index < argc; index++) {
        const char *flag = argv[index];
        const char *value = index + 1 < argc ? argv[index + 1] : NULL;
        const int audit_flag = audit_options_parse(&audit_flags, flag, value);
        if (audit_flag < 0) return usage();
        if (audit_flag) {
            index += audit_flag - 1;
            continue;
        }
        if (!strcmp(flag, "--no-prune")) options.prune_enabled = 0;
        else if (!strcmp(flag, "--no-mod11")) options.mod11_enabled = 0;
        else if (!strcmp(flag, "--diagnostics")) diagnostics = 1;
        else if (!value) return usage();
        else if (!strcmp(flag, "--plan-dir")) plan_directory = value, index++;
        else if (!strcmp(flag, "--weak") && !parse_count(value, 1, DUAL_DECIMAL_DIGITS, &weak)) index++;
        else if (!strcmp(flag, "--cut") && !parse_count(value, 0, DUAL_MAX_LEVELS, &cut)) index++;
        else if (!strcmp(flag, "--task-cap") && !parse_count(value, 1, 1L << 30, &task_cap)) index++;
        else if (!strcmp(flag, "--offset") && !wide_from_decimal(&options.offset, value)) {
            options.offset_enabled = 1;
            index++;
        } else return usage();
    }
    if (audit_options_check(&audit_flags)) return usage();
    options.weak = (int)weak;
    const int certified = options.prune_enabled && options.mod11_enabled && !options.weak && !options.offset_enabled;
    const int depth_stats_enabled = audit_flags.depth_stats, dump_nodes = audit_flags.dump_nodes;
    const sample_plan sample = audit_flags.sample;
    length_plan *plan = malloc(sizeof *plan);
    search_tables *tables = malloc(sizeof *tables);
    search_audit *audit = depth_stats_enabled ? calloc(1, sizeof *audit) : NULL;
    if (!plan || !tables || (depth_stats_enabled && !audit)) return 2;
    if (audit && dump_nodes) {
        audit->node_dump = stdout;
        audit->sample = sample;
    }
    if (audit) search_audit_print_build(stdout);
    if (sample.enabled) sample_plan_print(stdout, &sample);
    int status = 0;
    for (int bits = (int)(4 * (hex_from - 1) + 1); bits <= 4 * hex_to && status == 0; bits++) {
        if (length_plan_build(plan, bits)) {
            fprintf(stderr, "B=%d: no consistent assignment\n", bits);
            status = 2;
            break;
        }
        if (options.prune_enabled && (status = search_plan_load(plan, plan_directory)) != 0) break;
        search_tables_build(tables, plan, &options);
        hit_printer printer = {1, NULL, 0, 0};
        search_result result;
        search_length_audited(plan, tables, (int)cut, (int)task_cap, print_hit, &printer, &result, audit);
        printf("length B=%d nodes=%llu prunes=%llu leaves=%llu hits=%s complete=%d cut=%d frontier_depth=0 "
               "frontier_total=1 certified=%d\n", bits, (unsigned long long)result.counters.nodes,
               (unsigned long long)result.counters.prunes, (unsigned long long)result.counters.leaves,
               printer.list ? printer.list : "", result.complete, result.cut_used, certified);
        if (diagnostics) printf("straddle B=%d nodes=%llu\n", bits, (unsigned long long)result.counters.straddle);
        if (audit) search_audit_print(stdout, plan, result.cut_used, &audit->stats);
        if (audit && dump_nodes) search_audit_print_samples(stdout, plan, &audit->stats, result.complete);
        fflush(stdout);
        free(printer.list);
        if (!result.complete) status = 2;
    }
    if (audit && audit->mismatches) status = 3;     /* audit_mismatch lines were printed */
    free(plan);
    free(tables);
    free(audit);
    return status;
}
