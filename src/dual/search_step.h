/* Per-node step of the certified search for numbers palindromic in bases 2,
 * 10 and 16: the 2-adic common-prefix test (with the power-of-ten straddle
 * case), the dual-lattice window test, the mod 11 leaf sieve and the leaf
 * check. The CPU driver (search_cpu.c) runs it from an explicit stack; the
 * CUDA kernel runs the same functions.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). Transliterated from hexdfs (its fastk path: shared-prefix length from
 * the per-level width threshold, the reversed-prefix accumulator, the 2-adic
 * comparison, the mod 11 sieve and the leaf palindrome test), dual_pass and
 * dual_pass_child (window test), prune_cell_lo, and the TEST ONLY modes
 * TP_WEAKPAL and TP_OFFSET, all in engine/src/search.c. Node, prune and leaf
 * counts follow his increments exactly: every examined child is a node, a
 * rejected child is also a prune, and a completed number is a leaf when it
 * passes the leaf check and a prune when it does not.
 * Not mirrored (speed only): sibling-shared window products, the chunk
 * kernel's prefetching, and hi (no decision of the fast path reads it).
 * Device-safe: no libc, no 128-bit types, no recursion.
 */
#ifndef DUAL_SEARCH_STEP_H
#define DUAL_SEARCH_STEP_H

#include "decimal.h"
#include "plan.h"

/* Per-length tables derived from a length_plan (built on the host by search_tables_build). */
typedef struct {
    int sites;                                  /* 4 * hex_length */
    int word_bits;                              /* 64 * ceil(sites / 64): his accumulator width */
    int prune_enabled;                          /* 0 with --no-prune: no 2-adic, no dual test */
    int mod11_enabled;                          /* his leaf sieve; off in offset mode, as in his engine */
    int weak;                                   /* TEST ONLY (TP_WEAKPAL): 0, or digits that must mirror */
    int offset_enabled;                         /* TEST ONLY (TP_OFFSET): search N with N + offset a palindrome */
    wide_t offset;
    decimal_t root_decimal;                     /* root lo (+ offset) */
    uint32_t root_residue11;                    /* root lo mod 11 */
    decimal_t first_set[DUAL_MAX_LEVELS][16];   /* bits of orbits first assigned at the level, set by the digit */
    uint32_t add11[DUAL_MAX_LEVELS][16];        /* the same bits mod 11 */
    int width_digits[DUAL_MAX_LEVELS];          /* digits of hi - lo after the level (his ddig) */
    int power_of_two_digits[DUAL_MAX_BITS + 1]; /* [b]: digits of 2^(b-1), his dec_digits_of estimate */
    decimal_t threshold[DUAL_MAX_LEVELS];       /* 10^width_digits - width (his dstr / thr) */
    wide_t power_of_ten[DUAL_DECIMAL_DIGITS];   /* 10^i mod 2^512 */
    residue_t dual_add[DUAL_MAX_DUAL_LEVELS][16];   /* first_set mod 5^K, plain */
    residue_t dual_offset[DUAL_MAX_DUAL_LEVELS];    /* offset mod 5^K, plain */
} search_tables;

/* One node on the explicit stack. */
typedef struct {
    decimal_t decimal;          /* this node's lo (+ offset) in decimal */
    wide_t reversed;            /* reversal of the shared prefix mod 2^word_bits (his Rp); valid when prefix > 0 */
    int prefix;                 /* shared leading decimal digits of the node's interval (his mp) */
    uint32_t residue11;         /* lo mod 11 */
    int next_child;             /* viable index of the next child to examine */
    int dual_active;
    uint8_t dual_ok[16];
} search_frame;

typedef struct {
    uint64_t nodes, prunes, leaves, hits;
    uint64_t straddle;          /* children whose interval crosses a power of ten (diagnostic only) */
} search_counters;

enum { SEARCH_CHILD_DONE = 0, SEARCH_CHILD_DESCEND = 1, SEARCH_CHILD_HIT = 2 };

/* Keeps the low `bits` bits of value. */
DUAL_HD static inline void search_truncate(wide_t *value, int bits)
{
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) {
        const int low = 32 * index;
        if (low >= bits) value->limb[index] = 0;
        else if (bits - low < 32) value->limb[index] &= ((uint32_t)1 << (bits - low)) - 1u;
    }
}

/* 1 when the low `bits` bits of left and right agree. */
DUAL_HD static inline int search_low_bits_equal(const wide_t *left, const wide_t *right, int bits)
{
    for (int index = 0; 32 * index < bits; index++) {
        uint32_t difference = left->limb[index] ^ right->limb[index];
        if (bits - 32 * index < 32) difference &= ((uint32_t)1 << (bits - 32 * index)) - 1u;
        if (difference) return 0;
    }
    return 1;
}

/* Plain residue of a 512-bit value modulo the level's 5^K (his mod_reduce, then out of Montgomery form). */
DUAL_HD static inline residue_t search_plain_residue(const montgomery_context *context, const wide_t *value)
{
    const residue_t form = residue_from_wide(context, value);
    return residue_to_plain(context, &form);
}

/* Window test of dual_pass for one plain residue q: every window must hold. */
DUAL_HD static inline int search_dual_pass(const dual_level *level, const residue_t *target)
{
    for (int window = 0; window < level->window_count; window++) {
        const residue_t product = montgomery_multiply(&level->context, &level->lambda_form[window], target);
        const residue_t shifted = residue_add_mod(&level->context, &product, &level->negabs[window]);
        if (residue_compare(&level->span[window], &shifted) < 0) return 0;
    }
    return 1;
}

/* On entering a node at `depth`: decide the dual test for every child (hexdfs's dlv block). The test runs only
 * when the length has a dual level here, the node is not a parent of leaves and the node's shared prefix covers K
 * digits (mp >= K), exactly as on his fastk path. */
DUAL_HD static inline void search_node_begin(const length_plan *plan, const search_tables *tables,
                                             search_frame *frame, int depth, const wide_t *lo)
{
    frame->next_child = 0;
    frame->dual_active = 0;
    const int index = plan->dual_index[depth];
    if (!tables->prune_enabled || index < 0 || depth == plan->depth_max - 1) return;
    const dual_level *level = &plan->dual[index];
    if (frame->prefix < level->exponent) return;
    wide_t reversed = frame->reversed;
    search_truncate(&reversed, tables->word_bits);
    const residue_t target = search_plain_residue(&level->context, &reversed);
    const residue_t lo_residue = search_plain_residue(&level->context, lo);
    residue_t base = residue_sub_mod(&level->context, &target, &lo_residue);
    if (tables->offset_enabled) base = residue_sub_mod(&level->context, &base, &tables->dual_offset[index]);
    frame->dual_active = 1;
    for (int child = 0; child < plan->viable_count[depth]; child++) {
        const residue_t needed = residue_sub_mod(&level->context, &base, &tables->dual_add[index][child]);
        frame->dual_ok[child] = (uint8_t)search_dual_pass(level, &needed);
    }
}

/* Shared leading digits of the child's interval [lo, lo + width] from lo's decimal alone (hexdfs fastk). Counts
 * the straddle case, where the carry out of the low digits runs through only nines. */
DUAL_HD static inline int search_shared_prefix(const search_tables *tables, int depth, const decimal_t *decimal,
                                               int digit_count, search_counters *counters)
{
    const int width_digits = tables->width_digits[depth];
    int shared;
    if (width_digits <= 0 || digit_count < width_digits) {
        shared = width_digits <= 0 ? digit_count : 0;
    } else {
        /* carry iff (lo mod 10^k) > 10^k - width, compared chunk-wise from the top */
        const int full = width_digits / 9, partial = width_digits % 9;
        const decimal_t *threshold = &tables->threshold[depth];
        int comparison = 0;
        if (partial) {
            const uint32_t low = (full < decimal->count ? decimal->chunk[full] : 0u) % decimal_power_of_ten(partial);
            const uint32_t limit = threshold->chunk[full];
            if (low != limit) comparison = low > limit ? 1 : -1;
        }
        for (int chunk = full - 1; !comparison && chunk >= 0; chunk--) {
            const uint32_t low = chunk < decimal->count ? decimal->chunk[chunk] : 0u;
            const uint32_t limit = threshold->chunk[chunk];
            if (low != limit) comparison = low > limit ? 1 : -1;
        }
        if (comparison > 0) {
            int index = digit_count - width_digits - 1;
            while (index >= 0 && decimal_digit(decimal, digit_count, index) == 9) index--;
            if (index < 0) counters->straddle++;
            shared = index < 0 ? 0 : index;
        } else {
            shared = digit_count - width_digits;
        }
    }
    if (shared > digit_count) shared = digit_count;
    if (tables->weak && shared > tables->weak) shared = tables->weak;
    return shared;
}

/* reversed += digits [from, to) of the decimal, digit i (from the top) weighted 10^i (rev_add_digits). */
DUAL_HD static inline void search_add_reversed(const search_tables *tables, wide_t *reversed,
                                               const decimal_t *decimal, int digit_count, int from, int to)
{
    for (int index = from; index < to; index++) {
        const uint32_t digit = (uint32_t)decimal_digit(decimal, digit_count, index);
        const wide_t *power = &tables->power_of_ten[index];
        uint64_t carry = 0;
        for (int limb = 0; limb < DUAL_WIDE_LIMBS; limb++) {
            const uint64_t sum = (uint64_t)reversed->limb[limb] + (uint64_t)power->limb[limb] * digit + carry;
            reversed->limb[limb] = (uint32_t)sum;
            carry = sum >> 32;
        }
    }
}

/* The digit count his mod 11 sieve uses (dec_digits_of). Its loop steps the estimate digits(2^(bits-1)) down
 * while lo < 10^estimate and up while lo >= 10^estimate, never stopping for lo >= 10, so after its 8 rounds it
 * returns the estimate itself, which is one below the true count when lo >= 10^digits(2^(bits-1)). Mirrored
 * round by round; the estimate comes from an exact table (his double product equals it for every bits <= 2048). */
DUAL_HD static inline int search_reference_digit_count(const search_tables *tables, const wide_t *lo, int true_digits)
{
    int bits = 0;
    for (int index = DUAL_WIDE_LIMBS - 1; index >= 0 && !bits; index--) {
        for (int bit = 31; bit >= 0 && !bits; bit--) {
            if ((lo->limb[index] >> bit) & 1u) bits = 32 * index + bit + 1;
        }
    }
    if (bits <= 1) return 1;
    int estimate = tables->power_of_two_digits[bits];
    for (int round = 0; round < 8; round++) {
        if (estimate > 1 && true_digits <= estimate) {          /* lo < 10^estimate */
            estimate--;
            continue;
        }
        if (true_digits > estimate) {                           /* lo >= 10^estimate */
            estimate++;
            continue;
        }
        return estimate;
    }
    return estimate;
}

DUAL_HD static inline int search_leaf_accepts(const search_tables *tables, const decimal_t *decimal, int digit_count)
{
    if (tables->weak) {
        if (digit_count < tables->weak) return 0;
        for (int index = 0; index < tables->weak; index++) {
            if (decimal_digit(decimal, digit_count, index) != decimal_digit(decimal, digit_count, digit_count - 1 - index)) return 0;
        }
        return 1;
    }
    for (int index = 0; index < digit_count / 2; index++) {
        if (decimal_digit(decimal, digit_count, index) != decimal_digit(decimal, digit_count, digit_count - 1 - index)) return 0;
    }
    return 1;
}

/* Undo a child's assignment after its subtree (hexdfs clears the set mask again). */
DUAL_HD static inline void search_undo_child(const length_plan *plan, int depth, int child, wide_t *lo)
{
    wide_and_not(lo, &plan->set_mask[depth][child]);
}

/* Examine child `child` of the node in `frame` at `depth`. Returns SEARCH_CHILD_DONE (rejected, or a leaf that
 * failed the leaf check; lo unchanged), SEARCH_CHILD_HIT (a leaf that passed; its decimal is in out->decimal and lo
 * is unchanged) or SEARCH_CHILD_DESCEND (out is the child's frame, lo carries the child's bits; the caller undoes
 * them with search_undo_child after the subtree). */
DUAL_HD static inline int search_child(const length_plan *plan, const search_tables *tables, const search_frame *frame,
                                       int depth, int child, wide_t *lo, search_frame *out, search_counters *counters)
{
    if (frame->dual_active && !frame->dual_ok[child]) {
        counters->nodes++;
        counters->prunes++;
        return SEARCH_CHILD_DONE;
    }
    wide_or(lo, &plan->set_mask[depth][child]);
    counters->nodes++;
    const uint32_t residue11 = (frame->residue11 + tables->add11[depth][child]) % 11u;
    decimal_add(&out->decimal, &frame->decimal, &tables->first_set[depth][child]);
    const int digit_count = decimal_digit_count(&out->decimal);
    if (depth == plan->depth_max - 1) {
        /* An even-length decimal palindrome is divisible by 11 (his sieve, with his digit count). */
        int accepted = !(tables->mod11_enabled && residue11
                         && (search_reference_digit_count(tables, lo, digit_count) & 1) == 0);
        if (accepted) accepted = search_leaf_accepts(tables, &out->decimal, digit_count);
        search_undo_child(plan, depth, child, lo);
        if (!accepted) {
            counters->prunes++;
            return SEARCH_CHILD_DONE;
        }
        counters->leaves++;
        counters->hits++;
        return SEARCH_CHILD_HIT;
    }
    out->residue11 = residue11;
    out->prefix = 0;
    if (tables->prune_enabled) {
        int low_bits = 4 * (depth + 1);
        if (low_bits > tables->sites) low_bits = tables->sites;
        const int shared = search_shared_prefix(tables, depth, &out->decimal, digit_count, counters);
        if (shared > 0) {
            /* N ends with the reversed prefix: N = reversed (mod 2^min(shared, low_bits)) */
            const int reuse = frame->prefix > 0 && frame->prefix <= shared;
            if (reuse) out->reversed = frame->reversed;
            else wide_zero(&out->reversed);
            search_add_reversed(tables, &out->reversed, &out->decimal, digit_count, reuse ? frame->prefix : 0, shared);
            search_truncate(&out->reversed, tables->word_bits);
            out->prefix = shared;
            const int compared = shared < low_bits ? shared : low_bits;
            wide_t expected = out->reversed;
            if (tables->offset_enabled) wide_subtract(&expected, &tables->offset);   /* N + c = R  <=>  N = R - c */
            if (!search_low_bits_equal(&expected, lo, compared)) {
                search_undo_child(plan, depth, child, lo);
                counters->prunes++;
                return SEARCH_CHILD_DONE;
            }
        }
    }
    return SEARCH_CHILD_DESCEND;
}

#endif
