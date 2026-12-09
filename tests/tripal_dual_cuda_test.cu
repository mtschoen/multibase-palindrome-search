/* GPU regressions for the dual-lattice CUDA driver: the GPU search must count exactly what the CPU reference
 * search (src/dual/search_cpu.c, parity-tested against MuditAtrey's hexdfs) counts.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): hexdfs, dual_build,
 * dual_pass and dual_pass_child in engine/src/search.c, ported in src/dual and src/tripal_dual_cuda.cu.
 *
 * Usage: tripal_dual_cuda_test <parity plan root>
 * The root is bin/dual_lattice/parity_plans, filled by
 * `python -B -m unittest experiments.dual_lattice.test_parity_cpu` (plans his engine dumped for hex 1-30, 10 and
 * 64). A length his engine can build dual levels for fails the test when its plan is missing.
 */
#define main tripal_dual_cuda_program_main
#include "../src/tripal_dual_cuda.cu"
#undef main
#include <algorithm>
#include <string>
#include <vector>

static const char *plan_root;

struct length_state {
    length_plan plan;
    search_tables tables;
};

static bool decimal_less(const std::string &left, const std::string &right)
{
    if (left.size() != right.size()) return left.size() < right.size();
    return left < right;
}

/* Builds the plan for bits with the dual windows from <plan root>/<range>; false (after printing why) on error. */
static bool prepare_length(length_state *state, int bits, const char *range, const search_options *options)
{
    std::string directory = std::string(plan_root) + "/" + range;
    if (length_plan_build(&state->plan, bits)) {
        fprintf(stderr, "FAIL: B=%d has no consistent assignment\n", bits);
        return false;
    }
    if (options->prune_enabled && search_plan_load(&state->plan, directory.c_str()) != 0) {
        fprintf(stderr, "FAIL: B=%d needs plans from the Python parity tests in %s\n", bits, directory.c_str());
        return false;
    }
    search_tables_build(&state->tables, &state->plan, options);
    return true;
}

static void collect_hit(void *context, const char *decimal)
{
    static_cast<std::vector<std::string> *>(context)->push_back(decimal);
}

struct signature {
    search_counters counters;
    int complete, cut_used;
    std::vector<std::string> hits;      /* ascending */
};

static signature cpu_signature(const length_state *state, int cut)
{
    signature result;
    search_result cpu;
    search_length(&state->plan, &state->tables, cut, SEARCH_DEFAULT_TASK_CAP, collect_hit, &result.hits, &cpu);
    std::sort(result.hits.begin(), result.hits.end(), decimal_less);
    result.counters = cpu.counters;
    result.complete = cpu.complete;
    result.cut_used = cpu.cut_used;
    return result;
}

static signature gpu_signature(const length_state *state, const dual_cuda_options *options, long *reruns = nullptr)
{
    signature result;
    dual_cuda_result gpu;
    dual_cuda_search_length(&state->plan, &state->tables, options, &gpu);
    result.counters = gpu.counters;
    result.complete = gpu.complete;
    result.cut_used = gpu.cut_used;
    for (size_t index = 0; index < gpu.hit_count; index++) result.hits.push_back(gpu.hits[index]);
    if (reruns) *reruns += gpu.overflow_reruns;
    dual_cuda_result_free(&gpu);
    return result;
}

static bool same_signature(const signature &left, const signature &right)
{
    return left.counters.nodes == right.counters.nodes && left.counters.prunes == right.counters.prunes
        && left.counters.leaves == right.counters.leaves && left.counters.hits == right.counters.hits
        && left.counters.straddle == right.counters.straddle && left.complete == right.complete
        && left.cut_used == right.cut_used && left.hits == right.hits;
}

static void print_mismatch(const char *test, int bits, const char *setting, const signature &cpu, const signature &gpu)
{
    fprintf(stderr, "FAIL: %s B=%d %s: cpu nodes=%llu prunes=%llu leaves=%llu hits=%zu cut=%d complete=%d, "
                    "gpu nodes=%llu prunes=%llu leaves=%llu hits=%zu cut=%d complete=%d\n", test, bits, setting,
            (unsigned long long)cpu.counters.nodes, (unsigned long long)cpu.counters.prunes,
            (unsigned long long)cpu.counters.leaves, cpu.hits.size(), cpu.cut_used, cpu.complete,
            (unsigned long long)gpu.counters.nodes, (unsigned long long)gpu.counters.prunes,
            (unsigned long long)gpu.counters.leaves, gpu.hits.size(), gpu.cut_used, gpu.complete);
}

static dual_cuda_options default_options(void)
{
    dual_cuda_options options;
    options.cut = SEARCH_DEFAULT_CUT;
    options.task_cap = SEARCH_DEFAULT_TASK_CAP;
    options.frontier_depth = -1;
    options.shard_index = 0;
    options.shard_count = 1;
    options.buffer_capacity = DUAL_CUDA_DEFAULT_BUFFER_CAPACITY;
    options.node_budget = DUAL_CUDA_DEFAULT_NODE_BUDGET;
    return options;
}

static const search_options certified = {1, 1, 0, 0, {{0}}};

/* Hex 1 to 30 (B 1..120), plans dumped for hex 1-30: several frontier depths, both cut semantics. Frontier depth
 * 13 lies deeper than the cut, so the host applies the task restart; depth 3 lies above it, so the GPU does. A node
 * budget of 7 makes threads hand their stacks back and resume many times. */
static bool gpu_matches_cpu_small(void)
{
    static length_state state;
    struct setting {
        int depth;
        unsigned long long budget;
    };
    const setting settings[] = {{-1, DUAL_CUDA_DEFAULT_NODE_BUDGET}, {0, DUAL_CUDA_DEFAULT_NODE_BUDGET},
                                {3, DUAL_CUDA_DEFAULT_NODE_BUDGET}, {13, DUAL_CUDA_DEFAULT_NODE_BUDGET}, {0, 7}};
    const int cuts[] = {SEARCH_DEFAULT_CUT, 0};
    uint64_t total_nodes = 0;
    for (int bits = 1; bits <= 120; bits++) {
        if (!prepare_length(&state, bits, "1-30", &certified)) return false;
        for (int cut : cuts) {
            const signature cpu = cpu_signature(&state, cut);
            if (cut == SEARCH_DEFAULT_CUT) total_nodes += cpu.counters.nodes;
            for (const setting &chosen : settings) {
                dual_cuda_options options = default_options();
                options.cut = cut;
                options.frontier_depth = chosen.depth;
                options.node_budget = chosen.budget;
                const signature gpu = gpu_signature(&state, &options);
                if (!same_signature(cpu, gpu)) {
                    char description[96];
                    snprintf(description, sizeof description, "cut=%d frontier-depth=%d node-budget=%llu", cut,
                             chosen.depth, chosen.budget);
                    print_mismatch("gpu_matches_cpu_small", bits, description, cpu, gpu);
                    return false;
                }
            }
        }
    }
    printf("PASS: gpu_matches_cpu_small: B 1..120 equal at 5 frontier settings and cuts 12 and 0 (%llu nodes at cut 12)\n",
           (unsigned long long)total_nodes);
    return true;
}

/* A 16-entry buffer at hex 30 must give identical counts; weak J=1 at hex 10 has 36 hits at B=40, so a 4-entry
 * buffer overflows and must be split or re-run, never dropped. 1030953209871 (13 digits, 2 mod 11) pins the true
 * digit count of the mod 11 sieve. */
static bool forced_tiny_buffers(void)
{
    static length_state state;
    for (int bits = 117; bits <= 120; bits++) {
        if (!prepare_length(&state, bits, "1-30", &certified)) return false;
        dual_cuda_options options = default_options();
        options.buffer_capacity = 16;
        const signature cpu = cpu_signature(&state, SEARCH_DEFAULT_CUT);
        const signature gpu = gpu_signature(&state, &options);
        options.frontier_depth = 0;         /* resumed items overflow the 16-entry buffer */
        options.node_budget = 4;
        const signature resumed = gpu_signature(&state, &options);
        if (!same_signature(cpu, gpu) || !same_signature(cpu, resumed)) {
            print_mismatch("forced_tiny_buffers", bits, "capacity=16", cpu, same_signature(cpu, gpu) ? resumed : gpu);
            return false;
        }
    }
    const search_options weak = {1, 1, 1, 0, {{0}}};
    long reruns = 0;
    bool pinned = false;
    for (int bits = 37; bits <= 40; bits++) {
        if (!prepare_length(&state, bits, "10-10", &weak)) return false;
        dual_cuda_options options = default_options();
        options.buffer_capacity = 4;
        const signature cpu = cpu_signature(&state, SEARCH_DEFAULT_CUT);
        const signature gpu = gpu_signature(&state, &options, &reruns);
        if (!same_signature(cpu, gpu)) {
            print_mismatch("forced_tiny_buffers", bits, "weak=1 capacity=4", cpu, gpu);
            return false;
        }
        pinned = pinned || std::find(gpu.hits.begin(), gpu.hits.end(), "1030953209871") != gpu.hits.end();
    }
    if (reruns == 0 || !pinned) {
        fprintf(stderr, "FAIL: forced_tiny_buffers: overflow re-runs %ld (want > 0), 1030953209871 found %d\n", reruns,
                pinned);
        return false;
    }
    printf("PASS: forced_tiny_buffers: hex 30 at capacity 16 and weak hex 10 at capacity 4 equal the CPU "
           "(%ld overflow re-runs; 1030953209871 reported)\n", reruns);
    return true;
}

/* Shards 0/3, 1/3 and 2/3 at hex 64 (B 253..256) sum to the unsharded run, which equals the CPU. The shards use
 * frontier depth 6, above the cut, so the GPU applies the task restart. Cut 20 is included because there the
 * restart changes the counts (B=256: 813454 nodes at cut 20, 494898 at cut 12 and serially). */
static bool shards_match(const length_state *state, int bits, int cut)
{
    dual_cuda_options options = default_options();
    options.cut = cut;
    const signature cpu = cpu_signature(state, cut);
    const signature adaptive = gpu_signature(state, &options);
    options.frontier_depth = 6;
    const signature whole = gpu_signature(state, &options);
    if (!same_signature(cpu, adaptive) || !same_signature(cpu, whole)) {
        if (!same_signature(cpu, adaptive)) print_mismatch("shards_sum_to_whole", bits, "adaptive", cpu, adaptive);
        if (!same_signature(cpu, whole)) print_mismatch("shards_sum_to_whole", bits, "frontier depth 6", cpu, whole);
        return false;
    }
    signature sum = whole;
    sum.counters = search_counters();
    sum.hits.clear();
    for (int shard = 0; shard < 3; shard++) {
        options.shard_index = shard;
        options.shard_count = 3;
        const signature part = gpu_signature(state, &options);
        sum.counters.nodes += part.counters.nodes;
        sum.counters.prunes += part.counters.prunes;
        sum.counters.leaves += part.counters.leaves;
        sum.counters.hits += part.counters.hits;
        sum.counters.straddle += part.counters.straddle;
        sum.hits.insert(sum.hits.end(), part.hits.begin(), part.hits.end());
        if (part.cut_used != whole.cut_used || part.complete != whole.complete) {
            fprintf(stderr, "FAIL: shards_sum_to_whole B=%d shard %d/3 cut or completion differs\n", bits, shard);
            return false;
        }
    }
    std::sort(sum.hits.begin(), sum.hits.end(), decimal_less);
    if (!same_signature(sum, whole)) {
        print_mismatch("shards_sum_to_whole", bits, "sum of 3 shards", whole, sum);
        return false;
    }
    printf("PASS: shards_sum_to_whole: B=%d cut=%d nodes=%llu prunes=%llu leaves=%llu\n", bits, cut,
           (unsigned long long)whole.counters.nodes, (unsigned long long)whole.counters.prunes,
           (unsigned long long)whole.counters.leaves);
    return true;
}

static bool shards_sum_to_whole(void)
{
    static length_state state;
    for (int bits = 253; bits <= 256; bits++) {
        if (!prepare_length(&state, bits, "64-64", &certified)) return false;
        if (!shards_match(&state, bits, SEARCH_DEFAULT_CUT) || !shards_match(&state, bits, 20)) return false;
    }
    return true;
}

/* Threads that hit the node budget hand back one item per unfinished frame, so a full launch returns many more
 * items than it ran. With frontier depth 0 and a budget of 16 at B=255 (hex 64, 752754 nodes, subtrees about 30
 * levels deep) nearly every thread hits the budget; the resume buffer must grow and re-run a bounded number of
 * times instead of splitting nearly every launch. */
static bool budget_resumes_without_splitting(void)
{
    static length_state state;
    const int bits = 255;
    if (!prepare_length(&state, bits, "64-64", &certified)) return false;
    dual_cuda_options options = default_options();
    options.frontier_depth = 0;
    options.node_budget = 16;
    options.buffer_capacity = 1024;
    const signature cpu = cpu_signature(&state, SEARCH_DEFAULT_CUT);
    dual_cuda_result gpu;
    dual_cuda_search_length(&state.plan, &state.tables, &options, &gpu);
    signature result;
    result.counters = gpu.counters;
    result.complete = gpu.complete;
    result.cut_used = gpu.cut_used;
    const long reruns = gpu.overflow_reruns, launches = gpu.launches;
    dual_cuda_result_free(&gpu);
    if (!same_signature(cpu, result)) {
        print_mismatch("budget_resumes_without_splitting", bits, "frontier-depth=0 node-budget=16", cpu, result);
        return false;
    }
    if (reruns > 8) {
        fprintf(stderr, "FAIL: budget_resumes_without_splitting: %ld overflow re-runs in %ld launches (want <= 8)\n",
                reruns, launches);
        return false;
    }
    printf("PASS: budget_resumes_without_splitting: B=%d equal to the CPU; %ld overflow re-runs in %ld launches\n",
           bits, reruns, launches);
    return true;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: tripal_dual_cuda_test <parity plan root>\n");
        return 2;
    }
    plan_root = argv[1];
    const bool small = gpu_matches_cpu_small();
    const bool tiny = forced_tiny_buffers();
    const bool shards = shards_sum_to_whole();
    const bool budget = budget_resumes_without_splitting();
    return small && tiny && shards && budget ? 0 : 1;
}
