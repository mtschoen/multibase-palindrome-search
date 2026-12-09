/* Device side of the opt-in enumeration audit (--depth-stats, --dump-nodes) for the GPU driver, included by
 * src/tripal_dual_cuda.cu only. The audited kernel is a separate template instance, so the production kernel is
 * compiled without any of this.
 *
 * Instruments MuditAtrey's certified search, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT): the hexdfs
 * tree of engine/src/search.c as ported in search_step.h and run per frontier subtree by subtree_kernel. No search
 * logic lives here.
 *
 * Exactness under re-runs: each launch writes its records into device buffers that run_items zeroes before the
 * launch and adds to the host totals only on the credited path (no output buffer overflowed), exactly like the
 * search counters. A discarded launch therefore contributes nothing, and the re-run that replaces it contributes
 * once. Node lines (--dump-nodes) follow the same rule, with their own buffer, which grows and re-runs on overflow.
 * Include after CUDA_CHECK is defined.
 */
#ifndef DUAL_AUDIT_CUDA_CUH
#define DUAL_AUDIT_CUDA_CUH

#include <vector>

#include "audit.h"

typedef unsigned long long device_count;

/* What a launch writes its audit to; all NULL in a launch without the audit. */
typedef struct {
    depth_record *stats;                /* DEPTH_STATS_LEVELS entries */
    node_record *nodes;                 /* NULL without --dump-nodes */
    device_count *node_count;
    device_count node_capacity;
    sample_plan sample;                 /* which node lines to write */
} kernel_audit;

/* Records one examined child into the thread's local records and, with --dump-nodes, the node buffer. */
__device__ static inline void audit_device_observe(depth_record *local, const length_plan *plan,
                                                   const search_tables *tables, const search_frame *frame,
                                                   const search_frame *out, int depth, int child, const wide_t *lo,
                                                   int status, const kernel_audit *audit)
{
    node_record node;
    depth_stats_child_lo(plan, depth, child, lo, &node.lo);
    node.depth = depth + 1;
    node.outcome = depth_stats_outcome(plan, frame, depth, child, status);
    const uint64_t hash = depth_stats_hash(plan->bits, node.depth, &node.lo);
    depth_record_observe(&local[node.depth], node.outcome, hash, depth_stats_linear(&node.lo));
    if (audit->nodes && depth_stats_sampled(&audit->sample, node.depth, hash)) {
        depth_stats_node_fields(&node, plan, tables, frame, out, depth, child, lo);
        local[node.depth].emitted++;
        const device_count slot = atomicAdd(audit->node_count, 1ull);
        if (slot < audit->node_capacity) audit->nodes[slot] = node;
    }
}

/* Adds the thread's records of depths first..last to the launch totals. */
__device__ static inline void audit_device_flush(const depth_record *local, int first, int last,
                                                 const kernel_audit *audit)
{
    for (int depth = first; depth <= last; depth++) {
        const depth_record *record = &local[depth];
        depth_record *total = &audit->stats[depth];
        for (int outcome = 0; outcome < DEPTH_OUTCOME_COUNT; outcome++) {
            if (record->outcome[outcome]) atomicAdd((device_count *)&total->outcome[outcome], (device_count)record->outcome[outcome]);
        }
        atomicXor((device_count *)&total->hash_xor, (device_count)record->hash_xor);
        atomicAdd((device_count *)&total->hash_sum, (device_count)record->hash_sum);
        atomicAdd((device_count *)&total->linear_examined, (device_count)record->linear_examined);
        atomicAdd((device_count *)&total->linear_descended, (device_count)record->linear_descended);
        if (record->emitted) atomicAdd((device_count *)&total->emitted, (device_count)record->emitted);
    }
}

/* Host state of the audit for one length: the device buffers and what credited launches returned. */
typedef struct {
    bool dump;                          /* --dump-nodes */
    search_audit host;                  /* frontier records (shard 0), then credited device records */
    std::vector<node_record> nodes;     /* credited device node lines */
    kernel_audit device;
    size_t node_capacity;
} cuda_audit;

/* Device buffers for one length; the node buffer starts at capacity entries. */
static void audit_device_allocate(cuda_audit *audit, size_t capacity)
{
    audit->node_capacity = audit->dump ? capacity : 0;
    audit->device = kernel_audit{NULL, NULL, NULL, 0, audit->host.sample};
    CUDA_CHECK(cudaMalloc(&audit->device.stats, DEPTH_STATS_LEVELS * sizeof(depth_record)));
    if (audit->dump) {
        CUDA_CHECK(cudaMalloc(&audit->device.nodes, audit->node_capacity * sizeof(node_record)));
        CUDA_CHECK(cudaMalloc(&audit->device.node_count, sizeof(device_count)));
    }
    audit->device.node_capacity = audit->node_capacity;
}

static void audit_device_free(cuda_audit *audit)
{
    CUDA_CHECK(cudaFree(audit->device.stats));
    CUDA_CHECK(cudaFree(audit->device.nodes));
    CUDA_CHECK(cudaFree(audit->device.node_count));
    audit->device = kernel_audit{NULL, NULL, NULL, 0, audit->host.sample};
}

/* Before every launch: a launch starts with empty records. */
static void audit_launch_reset(cuda_audit *audit)
{
    CUDA_CHECK(cudaMemset(audit->device.stats, 0, DEPTH_STATS_LEVELS * sizeof(depth_record)));
    if (audit->dump) CUDA_CHECK(cudaMemset(audit->device.node_count, 0, sizeof(device_count)));
}

/* Node lines the last launch wanted to write (0 without --dump-nodes); above node_capacity it overflowed. */
static device_count audit_node_total(const cuda_audit *audit)
{
    device_count total = 0;
    if (audit->dump) CUDA_CHECK(cudaMemcpy(&total, audit->device.node_count, sizeof total, cudaMemcpyDeviceToHost));
    return total;
}

static void audit_grow_nodes(cuda_audit *audit, size_t needed)
{
    size_t grown = 2 * audit->node_capacity;
    if (grown < needed) grown = needed;
    CUDA_CHECK(cudaFree(audit->device.nodes));
    CUDA_CHECK(cudaMalloc(&audit->device.nodes, grown * sizeof(node_record)));
    audit->node_capacity = grown;
    audit->device.node_capacity = grown;
}

/* On the credited path only: add the launch's records and node lines to the length's totals. */
static void audit_credit(cuda_audit *audit, device_count node_total)
{
    depth_stats part;
    CUDA_CHECK(cudaMemcpy(part.depth, audit->device.stats, sizeof part.depth, cudaMemcpyDeviceToHost));
    depth_stats_merge(&audit->host.stats, &part);
    const size_t start = audit->nodes.size();
    audit->nodes.resize(start + (size_t)node_total);
    if (node_total) {
        CUDA_CHECK(cudaMemcpy(audit->nodes.data() + start, audit->device.nodes, (size_t)node_total * sizeof(node_record),
                              cudaMemcpyDeviceToHost));
    }
}

#endif
