/* Tests for the dual-lattice shared core (src/dual). The method under test is
 * MuditAtrey's, https://github.com/MuditAtrey/palindromes-2-10-16 (MIT); every
 * expected value here is computed by a different route (schoolbook multiply
 * with bitwise long division, string doubling, closed forms).
 *
 * Usage: dual_core_test <plan_directory> <scratch_directory> [montgomery_fixture]
 * plan_directory holds <bits>.plan files from the patched reference engine
 * (see experiments/dual_lattice/plan_format.md); the run fails if none exist.
 * montgomery_fixture (default tests/montgomery_edges.fixture, relative to the
 * working directory) holds edge residues for every K in 2..109 that Python
 * computed (experiments/dual_lattice/montgomery_fixture.py).
 */
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS 1   /* Windows CRT: plain fopen/strcpy are fine here */
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../src/dual/plan.h"

static int failures = 0;
static const char *plan_directory, *scratch_directory, *montgomery_fixture = "tests/montgomery_edges.fixture";

#define CHECK(condition, ...)                                                   \
    do {                                                                        \
        if (!(condition)) {                                                     \
            failures++;                                                         \
            printf("  FAILED %s:%d: ", __FILE__, __LINE__);                     \
            printf(__VA_ARGS__);                                                \
            printf("\n");                                                       \
        }                                                                       \
    } while (0)

static uint64_t random_state = 0x9E3779B97F4A7C15ull;

static uint64_t next_random(void)
{
    random_state ^= random_state << 13;
    random_state ^= random_state >> 7;
    random_state ^= random_state << 17;
    return random_state;
}

static void random_wide(wide_t *value, int bits)
{
    wide_zero(value);
    for (int index = 0; index < (bits + 31) / 32; index++) value->limb[index] = (uint32_t)(next_random() >> 16);
    if (bits % 32) value->limb[bits / 32] &= ((uint32_t)1 << (bits % 32)) - 1;
}

/* Reference remainder by bitwise long division; modulus must stay below 2^511. */
static wide_t reference_mod(const wide_t *value, const wide_t *modulus)
{
    wide_t remainder;
    wide_zero(&remainder);
    for (int bit = DUAL_MAX_BITS - 1; bit >= 0; bit--) {
        wide_shift_left_one(&remainder);
        remainder.limb[0] |= (uint32_t)wide_get_bit(value, bit);
        if (wide_compare(&remainder, modulus) >= 0) wide_subtract(&remainder, modulus);
    }
    return remainder;
}

static wide_t wide_of_residue(const residue_t *residue)
{
    wide_t wide;
    wide_zero(&wide);
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) wide.limb[index] = residue->limb[index];
    return wide;
}

static wide_t reference_power_of_five(int exponent)
{
    wide_t value;
    wide_from_u64(&value, 1);
    for (int step = 0; step < exponent; step++) wide_multiply_small_add(&value, 5, 0);
    return value;
}

static void test_montgomery_matches_naive(void)
{
    static const int exponents[] = {2, 13, 55, 109};
    printf("montgomery_matches_naive\n");
    for (int which = 0; which < 4; which++) {
        montgomery_context context;
        const wide_t modulus = reference_power_of_five(exponents[which]);
        CHECK(montgomery_init(&context, exponents[which]) == 0, "init %d", exponents[which]);
        wide_t reference_modulus = wide_of_residue(&context.modulus);
        CHECK(wide_compare(&reference_modulus, &modulus) == 0, "modulus 5^%d", exponents[which]);
        for (int trial = 0; trial < 10000; trial++) {
            wide_t left, right, product, expected;
            random_wide(&left, 256);
            random_wide(&right, 256);
            left = reference_mod(&left, &modulus);
            right = reference_mod(&right, &modulus);
            wide_multiply(&product, &left, &right);
            expected = reference_mod(&product, &modulus);
            const residue_t left_form = residue_from_wide(&context, &left);
            const residue_t right_form = residue_from_wide(&context, &right);
            const residue_t product_form = montgomery_multiply(&context, &left_form, &right_form);
            const residue_t plain = residue_to_plain(&context, &product_form);
            const wide_t actual = wide_of_residue(&plain);
            if (wide_compare(&actual, &expected) != 0) {
                CHECK(0, "K=%d trial %d product mismatch", exponents[which], trial);
                break;
            }
        }
        for (int trial = 0; trial < 1000; trial++) {   /* full 512-bit reduction and plain round trip */
            wide_t value;
            random_wide(&value, 512);
            const wide_t expected = reference_mod(&value, &modulus);
            const residue_t form = residue_from_wide(&context, &value);
            const residue_t plain = residue_to_plain(&context, &form);
            const wide_t actual = wide_of_residue(&plain);
            const residue_t again = residue_from_plain(&context, &plain);
            if (wide_compare(&actual, &expected) != 0 || residue_compare(&again, &form) != 0) {
                CHECK(0, "K=%d trial %d reduction mismatch", exponents[which], trial);
                break;
            }
        }
        for (int trial = 0; trial < 2000; trial++) {   /* modular add and subtract */
            wide_t left, right, expected_sum, expected_difference;
            random_wide(&left, 256);
            random_wide(&right, 256);
            left = reference_mod(&left, &modulus);
            right = reference_mod(&right, &modulus);
            expected_sum = left;
            wide_add(&expected_sum, &right);
            expected_sum = reference_mod(&expected_sum, &modulus);
            expected_difference = left;
            wide_add(&expected_difference, &modulus);
            wide_subtract(&expected_difference, &right);
            expected_difference = reference_mod(&expected_difference, &modulus);
            residue_t left_residue, right_residue;
            for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) {
                left_residue.limb[index] = left.limb[index];
                right_residue.limb[index] = right.limb[index];
            }
            const residue_t sum = residue_add_mod(&context, &left_residue, &right_residue);
            const residue_t difference = residue_sub_mod(&context, &left_residue, &right_residue);
            const wide_t sum_wide = wide_of_residue(&sum), difference_wide = wide_of_residue(&difference);
            if (wide_compare(&sum_wide, &expected_sum) != 0 || wide_compare(&difference_wide, &expected_difference) != 0) {
                CHECK(0, "K=%d trial %d add/sub mismatch", exponents[which], trial);
                break;
            }
        }
    }
    montgomery_context context;
    CHECK(montgomery_init(&context, 0) != 0 && montgomery_init(&context, 110) != 0, "exponent range");
}

/* Parses lowercase hex (no prefix) into a wide value; returns 0, or 1 when it is not hex or exceeds 512 bits. */
static int wide_from_hex(wide_t *value, const char *text)
{
    const size_t length = strlen(text);
    wide_zero(value);
    if (length == 0 || length > DUAL_MAX_BITS / 4) return 1;
    for (size_t index = 0; index < length; index++) {
        const char character = text[length - 1 - index];
        uint32_t nibble;
        if (character >= '0' && character <= '9') nibble = (uint32_t)(character - '0');
        else if (character >= 'a' && character <= 'f') nibble = (uint32_t)(character - 'a' + 10);
        else return 1;
        value->limb[index / 8] |= nibble << (4 * (index % 8));
    }
    return 0;
}

static residue_t residue_of_wide(const wide_t *wide)
{
    residue_t residue;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) residue.limb[index] = wide->limb[index];
    return residue;
}

/* Every K in 2..109 on the edge inputs of the Python fixture: 512-bit reductions (2^512 - 1, kQ, kQ - 1, high
 * half all ones, ...) and products of plain residues at the top of [0, Q). */
static void test_montgomery_edge_fixture(void)
{
    char kind[16], first[160], second[160], third[160];
    char line[700];
    int reductions = 0, products = 0, exponents_seen[DUAL_MAX_EXPONENT + 1] = {0};
    printf("montgomery_edge_fixture\n");
    FILE *fixture = fopen(montgomery_fixture, "r");
    CHECK(fixture != NULL, "fixture %s missing", montgomery_fixture);
    if (!fixture) return;
    while (fgets(line, sizeof line, fixture)) {
        int exponent;
        if (line[0] == '#' || line[0] == '\n') continue;
        const int fields = sscanf(line, "%15s %d %159s %159s %159s", kind, &exponent, first, second, third);
        montgomery_context context;
        if (fields < 4 || exponent < 2 || exponent > DUAL_MAX_EXPONENT || montgomery_init(&context, exponent)) {
            CHECK(0, "malformed fixture line %s", line);
            continue;
        }
        exponents_seen[exponent] = 1;
        wide_t left, right, expected;
        if (!strcmp(kind, "reduce") && fields == 4) {
            CHECK(!wide_from_hex(&left, first) && !wide_from_hex(&expected, second), "hex in %s", line);
            const residue_t form = residue_from_wide(&context, &left);
            const residue_t plain = residue_to_plain(&context, &form);
            const wide_t actual = wide_of_residue(&plain);
            const residue_t expected_residue = residue_of_wide(&expected);
            const residue_t expected_form = residue_from_plain(&context, &expected_residue);
            CHECK(wide_compare(&actual, &expected) == 0 && residue_compare(&form, &expected_form) == 0,
                  "K=%d reduce %s", exponent, first);
            reductions++;
        } else if (!strcmp(kind, "multiply") && fields == 5) {
            CHECK(!wide_from_hex(&left, first) && !wide_from_hex(&right, second) && !wide_from_hex(&expected, third),
                  "hex in %s", line);
            const residue_t left_plain = residue_of_wide(&left), right_plain = residue_of_wide(&right);
            const residue_t left_form = residue_from_plain(&context, &left_plain);
            const residue_t right_form = residue_from_plain(&context, &right_plain);
            const residue_t product_form = montgomery_multiply(&context, &left_form, &right_form);
            const residue_t plain = residue_to_plain(&context, &product_form);
            const wide_t actual = wide_of_residue(&plain);
            CHECK(wide_compare(&actual, &expected) == 0, "K=%d multiply %s %s", exponent, first, second);
            products++;
        } else {
            CHECK(0, "unknown fixture line %s", line);
        }
    }
    fclose(fixture);
    int covered = 0;
    for (int exponent = 2; exponent <= DUAL_MAX_EXPONENT; exponent++) covered += exponents_seen[exponent];
    CHECK(covered == DUAL_MAX_EXPONENT - 1, "fixture covers %d exponents", covered);
    printf("  %d reductions and %d products over %d exponents\n", reductions, products, covered);
}

/* Decimal string of a value by repeated doubling of a digit array (independent of wide_to_decimal). */
static void reference_decimal(const wide_t *value, char *out)
{
    int digits[DUAL_DECIMAL_CAPACITY] = {0};
    int count = 1;
    for (int bit = DUAL_MAX_BITS - 1; bit >= 0; bit--) {
        int carry = wide_get_bit(value, bit);
        for (int index = 0; index < count; index++) {
            const int doubled = digits[index] * 2 + carry;
            digits[index] = doubled % 10;
            carry = doubled / 10;
        }
        if (carry) digits[count++] = carry;
    }
    for (int index = 0; index < count; index++) out[index] = (char)('0' + digits[count - 1 - index]);
    out[count] = '\0';
}

static void check_decimal(const wide_t *value, const char *label)
{
    char expected[DUAL_DECIMAL_CAPACITY], actual[DUAL_DECIMAL_CAPACITY];
    reference_decimal(value, expected);
    const int count = wide_to_decimal(value, actual);
    CHECK(strcmp(expected, actual) == 0 && count == (int)strlen(expected), "%s: %s vs %s", label, actual, expected);
    wide_t parsed;
    CHECK(wide_from_decimal(&parsed, actual) == 0 && wide_compare(&parsed, value) == 0, "%s parse", label);
}

static void test_decimal_round_trip(void)
{
    printf("decimal_round_trip\n");
    wide_t value;
    for (int trial = 0; trial < 1000; trial++) {
        random_wide(&value, 1 + (int)(next_random() % 512));
        check_decimal(&value, "random");
    }
    wide_from_u64(&value, 0);
    check_decimal(&value, "zero");
    wide_from_u64(&value, 1);
    check_decimal(&value, "one");
    for (int exponent = 1; exponent <= 154; exponent++) {
        char text[DUAL_DECIMAL_CAPACITY];
        text[0] = '1';
        memset(text + 1, '0', (size_t)exponent);
        text[exponent + 1] = '\0';
        CHECK(wide_from_decimal(&value, text) == 0, "parse 10^%d", exponent);
        char printed[DUAL_DECIMAL_CAPACITY];
        wide_to_decimal(&value, printed);
        CHECK(strcmp(printed, text) == 0, "10^%d prints %s", exponent, printed);
        check_decimal(&value, "power of ten");
        memset(text, '9', (size_t)exponent);       /* 10^exponent - 1 */
        text[exponent] = '\0';
        CHECK(wide_from_decimal(&value, text) == 0, "parse 10^%d-1", exponent);
        wide_to_decimal(&value, printed);
        CHECK(strcmp(printed, text) == 0, "10^%d-1 prints %s", exponent, printed);
        check_decimal(&value, "power of ten minus one");
    }
    CHECK(wide_from_decimal(&value, "") != 0 && wide_from_decimal(&value, "12a") != 0, "bad text rejected");
    char overflow[DUAL_DECIMAL_CAPACITY];
    overflow[0] = '1';
    memset(overflow + 1, '0', 155);
    overflow[156] = '\0';
    CHECK(wide_from_decimal(&value, overflow) != 0, "10^155 overflows 512 bits");
    random_wide(&value, 512);
    const uint32_t remainder = wide_mod_small(&value, 1000003u);
    wide_t quotient = value;
    CHECK(wide_divide_small(&quotient, 1000003u) == remainder, "mod_small matches divide_small");
    wide_t mask;
    random_wide(&mask, 512);
    wide_t combined = value;
    wide_or(&combined, &mask);
    wide_and_not(&combined, &mask);
    wide_t expected = value;
    wide_and_not(&expected, &mask);
    CHECK(wide_compare(&combined, &expected) == 0, "or then and_not");
}

static void test_free_orbits_match_closed_form(void)
{
    printf("free_orbits_match_closed_form\n");
    length_plan *plan = malloc(sizeof *plan);
    for (int bits = 1; bits <= DUAL_MAX_BITS; bits++) {
        const int length = (bits + 3) / 4;
        const int half = (length + 1) / 2;
        const int expected = bits % 4 == 0 || bits % 4 == 3 ? 2 * half - 1 : half - 1;
        const int status = length_plan_build(plan, bits);
        CHECK(status == 0, "bits %d build failed", bits);
        if (status) continue;
        CHECK(plan->orbit_count == expected, "bits %d: %d free orbits, expected %d", bits, plan->orbit_count, expected);
        CHECK(plan->hex_length == length && plan->depth_max == half, "bits %d header", bits);
        wide_t seen;
        wide_zero(&seen);
        for (int index = 0; index < plan->orbit_count; index++) {      /* free orbits are disjoint */
            const wide_t before = seen;
            wide_or(&seen, &plan->orbit_mask[index]);
            wide_t grown = seen;
            wide_and_not(&grown, &before);
            CHECK(!wide_is_zero(&plan->orbit_mask[index]), "bits %d: empty orbit", bits);
            CHECK(wide_compare(&grown, &plan->orbit_mask[index]) == 0, "bits %d: orbit %d overlaps earlier orbits", bits, index);
        }
        CHECK(length_plan_undecided(plan, -1) == expected, "bits %d: undecided at root", bits);
        CHECK(length_plan_undecided(plan, half - 1) == 0, "bits %d: undecided at last level", bits);
    }
    /* 256 bits: the top digit needs bit 3 set, and every other digit is bit-reversal symmetric. */
    CHECK(length_plan_build(plan, 256) == 0, "build 256");
    CHECK(plan->viable_count[0] == 2 && plan->viable_digit[0][0] == 9 && plan->viable_digit[0][1] == 15,
          "level 0 digits are {9, F}");
    CHECK(plan->viable_count[1] == 4 && plan->viable_digit[1][0] == 0 && plan->viable_digit[1][1] == 6
          && plan->viable_digit[1][2] == 9 && plan->viable_digit[1][3] == 15, "level 1 digits are {0, 6, 9, F}");
    CHECK(wide_get_bit(&plan->root_lo, 255) && wide_get_bit(&plan->root_lo, 0), "top orbit forced one in lo");
    CHECK(wide_get_bit(&plan->root_hi, 255) && wide_get_bit(&plan->root_hi, 0), "hi covers all bits");
    wide_t above;
    wide_zero(&above);
    wide_set_bit(&above, 256);
    CHECK(wide_compare(&plan->root_hi, &above) < 0, "hi stays below 2^256");
    free(plan);
}

static void plan_path(char *out, size_t size, const char *directory, const char *name)
{
    snprintf(out, size, "%s/%s", directory, name);
}

static int file_exists(const char *path)
{
    FILE *file = fopen(path, "r");
    if (file) fclose(file);
    return file != NULL;
}

/* Copies a plan, applying one line edit: kind 'S' decrements the first window's span, 'N' its negabs,
 * 'U' increments the first undecided, 'E' drops the final end line. */
static void write_tampered(const char *source, const char *target, char kind)
{
    FILE *input = fopen(source, "r"), *output = fopen(target, "w");
    char line[1024];
    int done = 0;
    CHECK(input && output, "open tamper files %s", target);
    while (input && output && fgets(line, sizeof line, input)) {
        char lambda[200], negabs[200], span[200];
        long number;
        wide_t value, one;
        wide_from_u64(&one, 1);
        if (!done && kind == 'U' && sscanf(line, "undecided %ld", &number) == 1) {
            fprintf(output, "undecided %ld\n", number + 1);
            done = 1;
        } else if (!done && (kind == 'S' || kind == 'N') && sscanf(line, "window %199s %199s %199s", lambda, negabs, span) == 3) {
            char *field = kind == 'S' ? span : negabs;
            wide_from_decimal(&value, field);
            wide_subtract(&value, &one);
            wide_to_decimal(&value, field);
            fprintf(output, "window %s %s %s\n", lambda, negabs, span);
            done = 1;
        } else if (kind == 'E' && strncmp(line, "end", 3) == 0) {
            done = 1;
        } else {
            fputs(line, output);
        }
    }
    CHECK(done, "tamper %c found its target line", kind);
    if (input) fclose(input);
    if (output) fclose(output);
}

static void test_load_dual(void)
{
    printf("load_dual_accepts_real_plans / load_dual_rejects_tampered\n");
    length_plan *plan = malloc(sizeof *plan);
    char path[1024], tampered[1024], name[64];
    int loaded_windows = 0;
    for (int bits = 253; bits <= 260; bits++) {
        snprintf(name, sizeof name, "%d.plan", bits);
        plan_path(path, sizeof path, plan_directory, name);
        if (!file_exists(path)) {
            CHECK(0, "missing %s: generate plans with the patched engine (TP_PLANDUMP, see plan_format.md)", path);
            continue;
        }
        CHECK(length_plan_build(plan, bits) == 0, "build %d", bits);
        const int status = length_plan_load_dual(plan, path);
        CHECK(status == 0, "real plan %d rejected", bits);
        for (int index = 0; index < plan->dual_level_count; index++) {
            loaded_windows += plan->dual[index].window_count;
            CHECK(plan->dual_index[plan->dual[index].level] == index, "dual_index %d", bits);
        }
    }
    CHECK(loaded_windows > 0, "real plans carried windows");
    plan_path(path, sizeof path, plan_directory, "255.plan");
    if (file_exists(path)) {
        static const char kinds[] = {'S', 'N', 'U', 'E'};
        for (int which = 0; which < 4; which++) {
            snprintf(name, sizeof name, "tampered_%c.plan", kinds[which]);
            plan_path(tampered, sizeof tampered, scratch_directory, name);
            write_tampered(path, tampered, kinds[which]);
            CHECK(length_plan_build(plan, 255) == 0, "build 255");
            CHECK(length_plan_load_dual(plan, tampered) != 0, "tamper %c accepted", kinds[which]);
            CHECK(plan->dual_level_count == 0, "failed load leaves no levels");
            remove(tampered);
        }
        CHECK(length_plan_build(plan, 256) == 0 && length_plan_load_dual(plan, path) != 0, "wrong bit length accepted");
    }
    CHECK(length_plan_load_dual(plan, "no/such/file.plan") != 0, "missing file accepted");
    free(plan);
}

int main(int argument_count, char **arguments)
{
    if (argument_count != 3 && argument_count != 4) {
        fprintf(stderr, "usage: %s <plan_directory> <scratch_directory> [montgomery_fixture]\n", arguments[0]);
        return 2;
    }
    plan_directory = arguments[1];
    scratch_directory = arguments[2];
    if (argument_count == 4) montgomery_fixture = arguments[3];
    test_montgomery_matches_naive();
    test_montgomery_edge_fixture();
    test_decimal_round_trip();
    test_free_orbits_match_closed_form();
    test_load_dual();
    if (failures) {
        printf("dual core tests FAILED: %d failure(s)\n", failures);
        return 1;
    }
    printf("dual core tests passed\n");
    return 0;
}
