/* tripal_dual_cuda: the certified search for numbers palindromic in bases 2, 10 and 16 on a GPU, one line per bit
 * length. The host expands each length's search tree to a frontier (src/dual/frontier.c); every GPU thread then
 * runs one frontier subtree with the explicit-stack step functions of src/dual/search_step.h, the same code the
 * CPU reference (src/dual/search_cpu.c) runs, so the counts are those of the CPU reference.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): hexdfs, hexdfs_from, the task
 * cut of hexdfs_mt_once / tp_hexdfs_run_mt, dual_pass and dual_pass_child in engine/src/search.c, driven as
 *   TP_DUAL=1 tripal hexdfs --hex-from F --hex-to T --r5 0 --threads 2
 * with the dual windows his dual_build produced, read from plan files.
 *
 * Usage: tripal_dual_cuda <hex_from> <hex_to> [--plan-dir DIR] [--device N] [--shard K/M] [--frontier-depth D]
 *        [--cut C] [--task-cap N] [--buffer-capacity N] [--node-budget N] [--weak J] [--offset c] [--no-prune]
 *        [--no-mod11] [--diagnostics] [audit flags: src/dual/audit.h]
 *
 *   --plan-dir, --cut, --task-cap, --weak, --offset, --no-prune, --no-mod11, --diagnostics and the audit flags: as
 *   tripal_dual_cpu (a sharded run's audit records cover the shard; with --depth-stats each length also prints
 *   `audit_frontier B= depth= total=`, the frontier all shards share, total counted before the shard filter)
 *   --device N           CUDA device (default 0)
 *   --shard K/M          search only the frontier subtrees whose index is K mod M; shard 0 also counts the nodes
 *                        the host examined above the frontier, so the M shards sum to the whole length
 *   --frontier-depth D   expand to depth D (default: the first depth with at least 16384 subtrees)
 *   --buffer-capacity N  subtrees per launch, and the initial room for the hits and resumed nodes a launch
 *                        returns (default 131072); a launch that overflows is split or re-run, never credited
 *   --node-budget N      children one thread examines per launch before it hands its stack back (default 65536)
 *
 * Output per bit length: HIT <decimal> lines (ascending), then
 *   length B=<b> nodes=<n> prunes=<p> leaves=<l> hits=<comma list> complete=<0|1> cut=<c> frontier_depth=<d>
 *          frontier_total=<n> certified=<0|1> [shard=K/M]
 * cut is the task cut the counts used (0: serial). complete=0 (no HIT lines) when even cut 1 exceeds the task cap.
 * frontier_depth and frontier_total name the frontier the shards partition (total before the shard filter);
 * certified=1 when pruning and the mod 11 sieve are on and neither --weak nor --offset is set.
 * Exit status 0, or 2 on a usage, plan or incomplete-length error, or 3 when an audit run printed audit_mismatch.
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain sscanf and strcpy are fine here */
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <algorithm>
#include <string>
#include <vector>

#include <cuda_runtime.h>

#include "dual/frontier.h"

#define DUAL_CUDA_DEFAULT_BUFFER_CAPACITY ((size_t)1 << 17)
#define DUAL_CUDA_DEFAULT_TARGET_ITEMS ((size_t)1 << 14)
#define DUAL_CUDA_MAX_FRONTIER_ITEMS ((size_t)1 << 21)
#define DUAL_CUDA_DEFAULT_NODE_BUDGET 65536ull
#define DUAL_CUDA_BLOCK_SIZE 64

#define CUDA_CHECK(call) do { cudaError_t error = (call); if (error != cudaSuccess) { \
    fprintf(stderr, "CUDA error %s at %s:%d\n", cudaGetErrorString(error), __FILE__, __LINE__); exit(2); } } while (0)

#include "dual/audit_cuda.cuh"

typedef struct {
    int cut, task_cap;
    int frontier_depth;                 /* < 0: adaptive */
    int shard_index, shard_count;
    size_t buffer_capacity;
    unsigned long long node_budget;
} dual_cuda_options;

typedef struct {
    search_counters counters;
    int complete, cut_used, frontier_depth;
    size_t frontier_items;              /* frontier subtrees in this shard */
    size_t frontier_total;              /* frontier subtrees of the whole length, before the shard filter */
    long overflow_reruns;               /* launches discarded because a buffer overflowed */
    long launches;
    char **hits;                        /* ascending */
    size_t hit_count;
} dual_cuda_result;

/* One thread per item: examine the item's children (and their subtrees) until the node budget is spent, then hand
 * every unfinished node of the stack back as a resumed item. Audited is true only for the --depth-stats instance. */
template <bool Audited>
__global__ void subtree_kernel(const length_plan *__restrict__ plan, const search_tables *__restrict__ tables,
                               const frontier_item *__restrict__ items, unsigned item_count, int cut,
                               unsigned long long node_budget, search_counters *totals, decimal_t *hits,
                               device_count *hit_count, device_count hit_capacity, frontier_item *resumed,
                               device_count *resumed_count, device_count resumed_capacity, kernel_audit audit)
{
    const unsigned index = blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= item_count) return;
    search_frame frames[DUAL_MAX_LEVELS + 1];
    int chosen[DUAL_MAX_LEVELS];
    search_counters counters = {0, 0, 0, 0, 0};
    const int base = items[index].depth;
    depth_record local[Audited ? DEPTH_STATS_LEVELS : 1];
    if (Audited) memset(&local[base + 1], 0, (size_t)(plan->depth_max - base) * sizeof local[0]);
    wide_t lo = items[index].lo;
    frames[0] = items[index].frame;
    if (!items[index].begun) search_node_begin(plan, tables, &frames[0], base, &lo);
    int depth = base;
    for (;;) {
        search_frame *frame = &frames[depth - base];
        if (frame->next_child >= plan->viable_count[depth]) {
            if (depth == base) break;
            depth--;
            search_undo_child(plan, depth, chosen[depth], &lo);
            continue;
        }
        if (counters.nodes >= node_budget) {
            for (;; depth--) {
                if (frames[depth - base].next_child < plan->viable_count[depth]) {
                    const device_count slot = atomicAdd(resumed_count, 1ull);
                    if (slot < resumed_capacity) {
                        resumed[slot].frame = frames[depth - base];
                        resumed[slot].lo = lo;
                        resumed[slot].depth = depth;
                        resumed[slot].begun = 1;
                    }
                }
                if (depth == base) break;
                search_undo_child(plan, depth - 1, chosen[depth - 1], &lo);
            }
            break;
        }
        const int child = frame->next_child++;
        search_frame *out = &frames[depth + 1 - base];
        const int status = search_child(plan, tables, frame, depth, child, &lo, out, &counters);
        if (Audited) audit_device_observe(local, plan, tables, frame, out, depth, child, &lo, status, &audit);
        if (status == SEARCH_CHILD_HIT) {
            const device_count slot = atomicAdd(hit_count, 1ull);
            if (slot < hit_capacity) hits[slot] = out->decimal;
        } else if (status == SEARCH_CHILD_DESCEND) {
            chosen[depth] = child;
            depth++;
            if (depth == cut) out->prefix = 0;      /* a task: hexdfs_from restarts it with no shared prefix */
            search_node_begin(plan, tables, out, depth, &lo);
        }
    }
    atomicAdd((device_count *)&totals->nodes, (device_count)counters.nodes);
    atomicAdd((device_count *)&totals->prunes, (device_count)counters.prunes);
    atomicAdd((device_count *)&totals->leaves, (device_count)counters.leaves);
    atomicAdd((device_count *)&totals->hits, (device_count)counters.hits);
    atomicAdd((device_count *)&totals->straddle, (device_count)counters.straddle);
    if (Audited) audit_device_flush(local, base + 1, plan->depth_max, &audit);
}

typedef struct {
    length_plan *plan;
    search_tables *tables;
    frontier_item *items, *resumed;
    decimal_t *hits;
    search_counters *totals;
    device_count *hit_count, *resumed_count;
    size_t item_capacity, hit_capacity, resumed_capacity;
    int cut;
    unsigned long long node_budget;
    cuda_audit *audit;                  /* NULL: the production kernel */
} device_search;

static void add_counters(search_counters *sum, const search_counters *part)
{
    sum->nodes += part->nodes;
    sum->prunes += part->prunes;
    sum->leaves += part->leaves;
    sum->hits += part->hits;
    sum->straddle += part->straddle;
}

/* Grows a device output buffer to at least needed entries. */
template <typename Entry> static void grow_buffer(Entry **buffer, size_t *capacity, size_t needed)
{
    size_t grown = 2 * *capacity;
    if (grown < needed) grown = needed;
    CUDA_CHECK(cudaFree(*buffer));
    CUDA_CHECK(cudaMalloc(buffer, grown * sizeof **buffer));
    *capacity = grown;
}

/* Runs items[0, count) and credits counters, hits and resumed items only when no output buffer overflowed. A
 * launch whose hits overflow is split in halves (a single item re-runs with a larger hit buffer); a launch whose
 * resumed items overflow re-runs with a larger resume buffer. */
static void run_items(device_search *device, const frontier_item *items, size_t count, search_counters *counters,
                      std::vector<decimal_t> *hits, std::vector<frontier_item> *pending, dual_cuda_result *result)
{
    CUDA_CHECK(cudaMemcpy(device->items, items, count * sizeof *items, cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemset(device->totals, 0, sizeof *device->totals));
    CUDA_CHECK(cudaMemset(device->hit_count, 0, sizeof *device->hit_count));
    CUDA_CHECK(cudaMemset(device->resumed_count, 0, sizeof *device->resumed_count));
    const unsigned blocks = (unsigned)((count + DUAL_CUDA_BLOCK_SIZE - 1) / DUAL_CUDA_BLOCK_SIZE);
    cuda_audit *audit = device->audit;
    if (audit) {
        audit_launch_reset(audit);     /* read back only on the credited path below */
        subtree_kernel<true><<<blocks, DUAL_CUDA_BLOCK_SIZE>>>(
            device->plan, device->tables, device->items, (unsigned)count, device->cut, device->node_budget,
            device->totals, device->hits, device->hit_count, device->hit_capacity, device->resumed,
            device->resumed_count, device->resumed_capacity, audit->device);
    } else {
        const kernel_audit none = {};
        subtree_kernel<false><<<blocks, DUAL_CUDA_BLOCK_SIZE>>>(
            device->plan, device->tables, device->items, (unsigned)count, device->cut, device->node_budget,
            device->totals, device->hits, device->hit_count, device->hit_capacity, device->resumed,
            device->resumed_count, device->resumed_capacity, none);
    }
    CUDA_CHECK(cudaGetLastError());
    CUDA_CHECK(cudaDeviceSynchronize());
    result->launches++;
    device_count hit_total, resumed_total, node_total = 0;
    CUDA_CHECK(cudaMemcpy(&hit_total, device->hit_count, sizeof hit_total, cudaMemcpyDeviceToHost));
    CUDA_CHECK(cudaMemcpy(&resumed_total, device->resumed_count, sizeof resumed_total, cudaMemcpyDeviceToHost));
    if (audit) node_total = audit_node_total(audit);
    const bool nodes_overflowed = audit && audit->dump && node_total > audit->node_capacity;
    if (hit_total > device->hit_capacity || resumed_total > device->resumed_capacity || nodes_overflowed) {
        result->overflow_reruns++;
        if (nodes_overflowed) audit_grow_nodes(audit, (size_t)node_total);
        /* A thread hands back at most one item per frame of its stack, so the resume buffer grows to fit. */
        if (resumed_total > device->resumed_capacity) {
            grow_buffer(&device->resumed, &device->resumed_capacity, (size_t)resumed_total);
        }
        if (hit_total > device->hit_capacity) {
            if (count > 1) {
                run_items(device, items, count / 2, counters, hits, pending, result);
                run_items(device, items + count / 2, count - count / 2, counters, hits, pending, result);
                return;
            }
            grow_buffer(&device->hits, &device->hit_capacity, (size_t)hit_total);
        }
        run_items(device, items, count, counters, hits, pending, result);
        return;
    }
    search_counters part;
    CUDA_CHECK(cudaMemcpy(&part, device->totals, sizeof part, cudaMemcpyDeviceToHost));
    add_counters(counters, &part);
    const size_t hit_start = hits->size(), resumed_start = pending->size();
    hits->resize(hit_start + (size_t)hit_total);
    pending->resize(resumed_start + (size_t)resumed_total);
    if (hit_total) {
        CUDA_CHECK(cudaMemcpy(hits->data() + hit_start, device->hits, (size_t)hit_total * sizeof(decimal_t),
                              cudaMemcpyDeviceToHost));
    }
    if (resumed_total) {
        CUDA_CHECK(cudaMemcpy(pending->data() + resumed_start, device->resumed,
                              (size_t)resumed_total * sizeof(frontier_item), cudaMemcpyDeviceToHost));
    }
#if DUAL_AUDIT_FAULT == 3
    static bool fault_spent = false;    /* TEST ONLY: lose one resumed item */
    if (!fault_spent && resumed_total) {
        pending->pop_back();
        fault_spent = true;
    }
#endif
    if (audit) audit_credit(audit, node_total);
}

static bool decimal_text_less(const std::string &left, const std::string &right)
{
    if (left.size() != right.size()) return left.size() < right.size();
    return left < right;
}

void dual_cuda_result_free(dual_cuda_result *result)
{
    for (size_t index = 0; index < result->hit_count; index++) free(result->hits[index]);
    free(result->hits);
    result->hits = NULL;
    result->hit_count = 0;
}

/* Searches one bit length on the current device. Returns 0, or 1 when the frontier exceeds its size limit. With
 * audit (or NULL), also records every examined child of this shard: the host expansion's (shard 0 only, as with
 * the counters) and every credited launch's. */
int dual_cuda_search_length_audited(const length_plan *plan, const search_tables *tables,
                                    const dual_cuda_options *options, dual_cuda_result *result, cuda_audit *audit)
{
    memset(result, 0, sizeof *result);
    result->cut_used = frontier_choose_cut(plan, tables, options->cut, options->task_cap, &result->complete);
    if (!result->complete) return 0;    /* his TASK CAP EXCEEDED: nothing is credited */
    frontier front;
    search_counters above = {0, 0, 0, 0, 0};
    search_audit *host_audit = audit && options->shard_index == 0 ? &audit->host : NULL;
    if (frontier_expand_audited(plan, tables, result->cut_used, options->frontier_depth,
                                DUAL_CUDA_DEFAULT_TARGET_ITEMS, DUAL_CUDA_MAX_FRONTIER_ITEMS, &front, &above,
                                host_audit)) {
        fprintf(stderr, "B=%d: the frontier exceeds %zu subtrees; use a smaller --frontier-depth\n", plan->bits,
                (size_t)DUAL_CUDA_MAX_FRONTIER_ITEMS);
        result->complete = 0;
        return 1;
    }
    result->frontier_depth = front.depth;
    result->frontier_total = front.count;
    if (options->shard_index == 0) result->counters = above;
    std::vector<frontier_item> pending;
    for (size_t index = (size_t)options->shard_index; index < front.count; index += (size_t)options->shard_count) {
        pending.push_back(front.items[index]);
    }
    frontier_free(&front);
#if DUAL_AUDIT_FAULT == 1
    if (pending.size() > 1) pending.erase(pending.begin() + (std::ptrdiff_t)(pending.size() / 2));  /* TEST ONLY */
#elif DUAL_AUDIT_FAULT == 2
    if (!pending.empty()) pending.push_back(pending[pending.size() / 2]);                         /* TEST ONLY */
#elif DUAL_AUDIT_FAULT == 5
    if (pending.size() > 1) pending[0] = pending[1];   /* TEST ONLY: one subtree lost, another run twice */
#endif
    result->frontier_items = pending.size();

    device_search device;
    memset(&device, 0, sizeof device);
    device.cut = result->cut_used;
    device.node_budget = options->node_budget;
    device.item_capacity = device.hit_capacity = device.resumed_capacity = options->buffer_capacity;
    CUDA_CHECK(cudaMalloc(&device.plan, sizeof *plan));
    CUDA_CHECK(cudaMalloc(&device.tables, sizeof *tables));
    CUDA_CHECK(cudaMalloc(&device.items, device.item_capacity * sizeof(frontier_item)));
    CUDA_CHECK(cudaMalloc(&device.resumed, device.resumed_capacity * sizeof(frontier_item)));
    CUDA_CHECK(cudaMalloc(&device.hits, device.hit_capacity * sizeof(decimal_t)));
    CUDA_CHECK(cudaMalloc(&device.totals, sizeof *device.totals));
    CUDA_CHECK(cudaMalloc(&device.hit_count, sizeof *device.hit_count));
    CUDA_CHECK(cudaMalloc(&device.resumed_count, sizeof *device.resumed_count));
    CUDA_CHECK(cudaMemcpy(device.plan, plan, sizeof *plan, cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(device.tables, tables, sizeof *tables, cudaMemcpyHostToDevice));
    if (audit) audit_device_allocate(audit, options->buffer_capacity);
    device.audit = audit;

    std::vector<decimal_t> hits;
    std::vector<frontier_item> batch;
    while (!pending.empty()) {
        const size_t take = std::min(pending.size(), device.item_capacity);
        batch.assign(pending.end() - (std::ptrdiff_t)take, pending.end());
        pending.resize(pending.size() - take);
        run_items(&device, batch.data(), batch.size(), &result->counters, &hits, &pending, result);
    }
    CUDA_CHECK(cudaFree(device.plan));
    CUDA_CHECK(cudaFree(device.tables));
    CUDA_CHECK(cudaFree(device.items));
    CUDA_CHECK(cudaFree(device.resumed));
    CUDA_CHECK(cudaFree(device.hits));
    CUDA_CHECK(cudaFree(device.totals));
    CUDA_CHECK(cudaFree(device.hit_count));
    CUDA_CHECK(cudaFree(device.resumed_count));
    if (audit) audit_device_free(audit);

    std::vector<std::string> text;
    char digits[DUAL_DECIMAL_DIGITS + 1];
    for (const decimal_t &hit : hits) {
        decimal_to_string(&hit, digits);
        text.push_back(digits);
    }
    std::sort(text.begin(), text.end(), decimal_text_less);
    result->hit_count = text.size();
    result->hits = (char **)malloc((text.size() + 1) * sizeof(char *));
    if (!result->hits) abort();
    for (size_t index = 0; index < text.size(); index++) {
        result->hits[index] = (char *)malloc(text[index].size() + 1);
        if (!result->hits[index]) abort();
        strcpy(result->hits[index], text[index].c_str());
    }
    return 0;
}

int dual_cuda_search_length(const length_plan *plan, const search_tables *tables, const dual_cuda_options *options,
                            dual_cuda_result *result)
{
    return dual_cuda_search_length_audited(plan, tables, options, result, NULL);
}

static int parse_count(const char *text, long minimum, long maximum, long *value)
{
    char *end;
    if (text[0] < '0' || text[0] > '9') return 1;
    *value = strtol(text, &end, 10);
    return *end != '\0' || *value < minimum || *value > maximum;
}

static int parse_shard(const char *text, int *index, int *count)
{
    char *end;
    if (text[0] < '0' || text[0] > '9') return 1;
    const long shard_index = strtol(text, &end, 10);
    if (*end != '/' || end[1] < '1' || end[1] > '9') return 1;
    const long shard_count = strtol(end + 1, &end, 10);
    if (*end != '\0' || shard_count > 1000000 || shard_index >= shard_count) return 1;
    *index = (int)shard_index;
    *count = (int)shard_count;
    return 0;
}

static int usage(void)
{
    fprintf(stderr, "usage: tripal_dual_cuda <hex_from> <hex_to> [--plan-dir DIR] [--device N] [--shard K/M] "
                    "[--frontier-depth D] [--cut C] [--task-cap N] [--buffer-capacity N] [--node-budget N] "
                    "[--weak J] [--offset c] [--no-prune] [--no-mod11] [--diagnostics] [--depth-stats] "
                    "[--dump-nodes] [--sample-nodes SEED] [--sample-rates d=s,...]\n");
    return 2;
}

int main(int argc, char **argv)
{
    long hex_from, hex_to, number, device = 0, weak = 0;
    const char *plan_directory = NULL;
    int diagnostics = 0, mismatched = 0;
    search_options search = {1, 1, 0, 0, {{0}}};
    audit_options audit_flags;
    audit_options_init(&audit_flags);
    dual_cuda_options options = {SEARCH_DEFAULT_CUT, SEARCH_DEFAULT_TASK_CAP, -1, 0, 1,
                                 DUAL_CUDA_DEFAULT_BUFFER_CAPACITY, DUAL_CUDA_DEFAULT_NODE_BUDGET};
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
        if (!strcmp(flag, "--no-prune")) search.prune_enabled = 0;
        else if (!strcmp(flag, "--no-mod11")) search.mod11_enabled = 0;
        else if (!strcmp(flag, "--diagnostics")) diagnostics = 1;
        else if (!value) return usage();
        else if (!strcmp(flag, "--plan-dir")) plan_directory = value, index++;
        else if (!strcmp(flag, "--device") && !parse_count(value, 0, 255, &device)) index++;
        else if (!strcmp(flag, "--shard") && !parse_shard(value, &options.shard_index, &options.shard_count)) index++;
        else if (!strcmp(flag, "--frontier-depth") && !parse_count(value, 0, DUAL_MAX_LEVELS, &number)) {
            options.frontier_depth = (int)number;
            index++;
        } else if (!strcmp(flag, "--cut") && !parse_count(value, 0, DUAL_MAX_LEVELS, &number)) {
            options.cut = (int)number;
            index++;
        } else if (!strcmp(flag, "--task-cap") && !parse_count(value, 1, 1L << 30, &number)) {
            options.task_cap = (int)number;
            index++;
        } else if (!strcmp(flag, "--buffer-capacity") && !parse_count(value, 1, 1L << 24, &number)) {
            options.buffer_capacity = (size_t)number;
            index++;
        } else if (!strcmp(flag, "--node-budget") && !parse_count(value, 1, 1L << 30, &number)) {
            options.node_budget = (unsigned long long)number;
            index++;
        } else if (!strcmp(flag, "--weak") && !parse_count(value, 1, DUAL_DECIMAL_DIGITS, &weak)) index++;
        else if (!strcmp(flag, "--offset") && !wide_from_decimal(&search.offset, value)) {
            search.offset_enabled = 1;
            index++;
        } else return usage();
    }
    search.weak = (int)weak;
    const int certified = search.prune_enabled && search.mod11_enabled && !search.weak && !search.offset_enabled;
    if (audit_options_check(&audit_flags)) return usage();
    if (audit_flags.depth_stats) search_audit_print_build(stdout);
    if (audit_flags.sample.enabled) sample_plan_print(stdout, &audit_flags.sample);
    CUDA_CHECK(cudaSetDevice((int)device));
    length_plan *plan = (length_plan *)malloc(sizeof *plan);
    search_tables *tables = (search_tables *)malloc(sizeof *tables);
    if (!plan || !tables) return 2;
    int status = 0;
    for (int bits = (int)(4 * (hex_from - 1) + 1); bits <= 4 * hex_to && status == 0; bits++) {
        if (length_plan_build(plan, bits)) {
            fprintf(stderr, "B=%d: no consistent assignment\n", bits);
            status = 2;
            break;
        }
        if (search.prune_enabled && (status = search_plan_load(plan, plan_directory)) != 0) break;
        search_tables_build(tables, plan, &search);
        dual_cuda_result result;
        cuda_audit *audit = audit_flags.depth_stats ? new cuda_audit() : NULL;
        if (audit && audit_flags.dump_nodes) {
            audit->dump = true;
            audit->host.node_dump = stdout;
            audit->host.sample = audit_flags.sample;
        }
        if (dual_cuda_search_length_audited(plan, tables, &options, &result, audit)) status = 2;
        if (audit) audit_print_nodes(audit, bits);
        if (result.complete) {
            for (size_t index = 0; index < result.hit_count; index++) printf("HIT %s\n", result.hits[index]);
        }
        printf("length B=%d nodes=%llu prunes=%llu leaves=%llu hits=", bits,
               (unsigned long long)result.counters.nodes, (unsigned long long)result.counters.prunes,
               (unsigned long long)result.counters.leaves);
        for (size_t index = 0; result.complete && index < result.hit_count; index++) {
            printf("%s%s", index ? "," : "", result.hits[index]);
        }
        printf(" complete=%d cut=%d frontier_depth=%d frontier_total=%zu certified=%d", result.complete,
               result.cut_used, result.frontier_depth, result.frontier_total, certified);
        if (options.shard_count > 1) printf(" shard=%d/%d", options.shard_index, options.shard_count);
        printf("\n");
        if (diagnostics) {
            printf("straddle B=%d nodes=%llu\n", bits, (unsigned long long)result.counters.straddle);
            printf("frontier B=%d depth=%d subtrees=%zu launches=%ld overflow_reruns=%ld\n", bits,
                   result.frontier_depth, result.frontier_items, result.launches, result.overflow_reruns);
        }
        if (audit) {
            mismatched |= audit_print_length(audit, plan, result.cut_used, result.frontier_depth,
                                             result.frontier_total, result.complete);
        }
        delete audit;
        fflush(stdout);
        if (!result.complete) status = 2;
        dual_cuda_result_free(&result);
    }
    free(plan);
    free(tables);
    return mismatched ? 3 : status;
}
