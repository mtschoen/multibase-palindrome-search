/* Loader and independent re-verifier for dual-lattice plan files (format in
 * experiments/dual_lattice/plan_format.md). Host only.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). The windows come from his dual_build in engine/src/search.c; the
 * check here recomputes neg/pos sums, negabs and span from the orbit masks
 * with our Montgomery arithmetic (the window test of dual_pass relies on
 * exactly these quantities) and rejects any file that disagrees.
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain fopen/strcpy are fine here */
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "plan.h"

#define TOKEN_LIMIT 5
#define TOKEN_LENGTH 200

typedef struct {
    FILE *file;
    int count;                          /* tokens on the current line; 0 at end of file */
    char token[TOKEN_LIMIT][TOKEN_LENGTH];
} line_reader;

static int read_line(line_reader *reader)
{
    char line[1024];
    while (fgets(line, sizeof line, reader->file)) {
        reader->count = 0;
        for (char *cursor = strtok(line, " \t\r\n"); cursor; cursor = strtok(NULL, " \t\r\n")) {
            if (reader->count == TOKEN_LIMIT || strlen(cursor) >= TOKEN_LENGTH) {
                reader->count = -1;
                return 0;
            }
            strcpy(reader->token[reader->count++], cursor);
        }
        if (reader->count > 0) return 0;
    }
    reader->count = 0;
    return 0;
}

/* Returns 0 when the current line is `key` followed by exactly `values` tokens. */
static int expect_key(line_reader *reader, const char *key, int values)
{
    if (reader->count != values + 1 || strcmp(reader->token[0], key) != 0) return 1;
    return 0;
}

static int parse_integer(const char *text, long *value)
{
    char *end;
    if (text[0] < '0' || text[0] > '9') return 1;
    *value = strtol(text, &end, 10);
    return *end != '\0';
}

static int parse_residue(const char *text, residue_t *value)
{
    wide_t wide;
    if (wide_from_decimal(&wide, text)) return 1;
    for (int index = DUAL_RESIDUE_LIMBS; index < DUAL_WIDE_LIMBS; index++) {
        if (wide.limb[index]) return 1;
    }
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) value->limb[index] = wide.limb[index];
    return 0;
}

static void residue_to_wide(wide_t *wide, const residue_t *value)
{
    wide_zero(wide);
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) wide->limb[index] = value->limb[index];
}

/* Recomputes negabs and span for lambda over the undecided orbit masks. Returns
 * non-zero when the span is not below N (a wide window proves nothing). */
static int window_values(const length_plan *plan, const montgomery_context *context, const residue_t *lambda,
                         int level, residue_t *negabs, wide_t *span)
{
    wide_t positive_sum, negative_sum, modulus_wide;
    wide_zero(&positive_sum);
    wide_zero(&negative_sum);
    residue_to_wide(&modulus_wide, &context->modulus);
    memset(negabs, 0, sizeof *negabs);
    for (int index = 0; index < plan->orbit_count; index++) {
        if (plan->orbit_level[index] <= level) continue;
        const residue_t mask_form = residue_from_wide(context, &plan->orbit_mask[index]);
        const residue_t value = montgomery_multiply(context, lambda, &mask_form);   /* lambda * mask mod N */
        residue_t doubled = value;
        residue_add_raw(&doubled, &value);
        wide_t addend;
        if (residue_compare(&doubled, &context->modulus) >= 0) {     /* value > N/2: centred negative */
            residue_t magnitude = context->modulus;
            residue_subtract_raw(&magnitude, &value);
            residue_to_wide(&addend, &magnitude);
            wide_add(&negative_sum, &addend);
            *negabs = residue_add_mod(context, negabs, &magnitude);
        } else {
            residue_to_wide(&addend, &value);
            wide_add(&positive_sum, &addend);
        }
    }
    *span = positive_sum;
    wide_add(span, &negative_sum);
    return wide_compare(span, &modulus_wide) >= 0;
}

static int load_windows(length_plan *plan, line_reader *reader, dual_level *level)
{
    wide_t previous_span;
    wide_zero(&previous_span);
    while (reader->count > 0 && strcmp(reader->token[0], "window") == 0) {
        const int slot = level->window_count;
        residue_t lambda, file_negabs, file_span, expected_negabs;
        wide_t expected_span, file_span_wide;
        if (expect_key(reader, "window", 3) || slot >= DUAL_WINDOW_LIMIT) return 1;
        if (parse_residue(reader->token[1], &lambda) || parse_residue(reader->token[2], &file_negabs)
            || parse_residue(reader->token[3], &file_span)) return 1;
        if (residue_compare(&lambda, &level->context.modulus) >= 0
            || residue_compare(&file_negabs, &level->context.modulus) >= 0
            || residue_compare(&file_span, &level->context.modulus) >= 0) return 1;
        if (window_values(plan, &level->context, &lambda, level->level, &expected_negabs, &expected_span)) return 1;
        residue_to_wide(&file_span_wide, &file_span);
        if (wide_compare(&expected_span, &file_span_wide) != 0) return 1;
        if (residue_compare(&expected_negabs, &file_negabs) != 0) return 1;
        if (wide_compare(&file_span_wide, &previous_span) < 0) return 1;
        previous_span = file_span_wide;
        level->lambda_form[slot] = residue_from_plain(&level->context, &lambda);
        level->negabs[slot] = file_negabs;
        level->span[slot] = file_span;
        level->window_count++;
        read_line(reader);
    }
    return level->window_count == 0;
}

static int load_level(length_plan *plan, line_reader *reader, int previous_depth, dual_level *level)
{
    long depth, exponent, undecided;
    if (expect_key(reader, "level", 1) || parse_integer(reader->token[1], &depth)) return 1;
    read_line(reader);
    if (expect_key(reader, "modulus_exponent", 1) || parse_integer(reader->token[1], &exponent)) return 1;
    read_line(reader);
    if (expect_key(reader, "undecided", 1) || parse_integer(reader->token[1], &undecided)) return 1;
    read_line(reader);
    if (depth <= previous_depth || depth >= plan->depth_max) return 1;
    if (exponent < 2 || exponent > DUAL_MAX_EXPONENT) return 1;
    if (undecided != length_plan_undecided(plan, (int)depth)) return 1;
    level->level = (int)depth;
    level->exponent = (int)exponent;
    level->undecided = (int)undecided;
    level->window_count = 0;
    if (montgomery_init(&level->context, (int)exponent)) return 1;
    return load_windows(plan, reader, level);
}

static int load_stream(length_plan *plan, line_reader *reader)
{
    static const char *const header_keys[] = {"bits", "hex_length", "depth_max", "reference_sha", "flint_version"};
    long header_value[3];
    for (int index = 0; index < 5; index++) {
        if (expect_key(reader, header_keys[index], 1)) return 1;
        if (index < 3 && parse_integer(reader->token[1], &header_value[index])) return 1;
        read_line(reader);
    }
    if (header_value[0] != plan->bits || header_value[1] != plan->hex_length || header_value[2] != plan->depth_max) {
        return 1;
    }
    int previous_depth = 0;
    while (reader->count > 0 && strcmp(reader->token[0], "level") == 0) {
        if (plan->dual_level_count >= DUAL_MAX_DUAL_LEVELS) return 1;
        dual_level *level = &plan->dual[plan->dual_level_count];
        if (load_level(plan, reader, previous_depth, level)) return 1;
        previous_depth = level->level;
        plan->dual_index[level->level] = plan->dual_level_count++;
    }
    if (expect_key(reader, "end", 0)) return 1;
    read_line(reader);
    return reader->count != 0;          /* nothing may follow `end`; -1 (bad line) also fails */
}

int length_plan_load_dual(length_plan *plan, const char *plan_path)
{
    line_reader *reader = calloc(1, sizeof *reader);
    int status = 1;
    plan->dual_level_count = 0;
    for (int level = 0; level < DUAL_MAX_LEVELS; level++) plan->dual_index[level] = -1;
    if (!reader) return 1;
    reader->file = fopen(plan_path, "r");
    if (reader->file) {
        read_line(reader);
        status = reader->count > 0 ? load_stream(plan, reader) : 1;
        fclose(reader->file);
    }
    free(reader);
    if (status) {
        plan->dual_level_count = 0;
        for (int level = 0; level < DUAL_MAX_LEVELS; level++) plan->dual_index[level] = -1;
    }
    return status;
}
