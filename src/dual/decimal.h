/* Decimal values carried down the search as base-10^9 chunks.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). Transliterated from dec9 (dec9_from_bn, dec9_add, dec9_digit,
 * dec9_to_str) in engine/src/search.c: hexdfs keeps each node's decimal value
 * and gets a child's by adding the decimal of the bits the child sets.
 * Differences: chunks are stored least significant first and sized for our
 * 512-bit values plus a 512-bit test offset.
 * Device-safe: no libc.
 */
#ifndef DUAL_DECIMAL_H
#define DUAL_DECIMAL_H

#include "wide.h"

#define DUAL_DECIMAL_BASE 1000000000u
/* lo + offset < 2^513 has at most 155 digits; 18 chunks hold 162. */
#define DUAL_DECIMAL_CHUNKS 18
#define DUAL_DECIMAL_DIGITS (9 * DUAL_DECIMAL_CHUNKS)

typedef struct {
    uint32_t chunk[DUAL_DECIMAL_CHUNKS];  /* chunk[0] least significant */
    int count;                            /* chunks in use; 1 for zero */
} decimal_t;

DUAL_HD static inline uint32_t decimal_power_of_ten(int exponent)
{
    uint32_t value = 1;
    for (int step = 0; step < exponent; step++) value *= 10u;
    return value;
}

DUAL_HD static inline void decimal_from_wide(decimal_t *decimal, const wide_t *value)
{
    wide_t rest = *value;
    decimal->count = 0;
    for (int index = 0; index < DUAL_DECIMAL_CHUNKS; index++) decimal->chunk[index] = 0;
    do {
        decimal->chunk[decimal->count++] = wide_divide_small(&rest, DUAL_DECIMAL_BASE);
    } while (!wide_is_zero(&rest) && decimal->count < DUAL_DECIMAL_CHUNKS);
}

/* sum = left + right (dec9_add). sum may alias either input. */
DUAL_HD static inline void decimal_add(decimal_t *sum, const decimal_t *left, const decimal_t *right)
{
    const int count = left->count > right->count ? left->count : right->count;
    uint32_t carry = 0;
    for (int index = 0; index < count; index++) {
        const uint32_t left_chunk = index < left->count ? left->chunk[index] : 0u;
        const uint32_t right_chunk = index < right->count ? right->chunk[index] : 0u;
        uint32_t total = left_chunk + right_chunk + carry;     /* below 2 * 10^9 + 1 < 2^32 */
        carry = total >= DUAL_DECIMAL_BASE;
        if (carry) total -= DUAL_DECIMAL_BASE;
        sum->chunk[index] = total;
    }
    int total_count = count;
    if (carry && count < DUAL_DECIMAL_CHUNKS) sum->chunk[total_count++] = 1;
    for (int index = total_count; index < DUAL_DECIMAL_CHUNKS; index++) sum->chunk[index] = 0;
    sum->count = total_count;
}

/* Digits of the value; zero has one. */
DUAL_HD static inline int decimal_digit_count(const decimal_t *decimal)
{
    uint32_t top = decimal->chunk[decimal->count - 1];
    int digits = 1;
    while (top >= 10u) {
        top /= 10u;
        digits++;
    }
    return 9 * (decimal->count - 1) + digits;
}

/* The digit `place` positions above the least significant one. */
DUAL_HD static inline int decimal_digit_from_bottom(const decimal_t *decimal, int place)
{
    return (int)((decimal->chunk[place / 9] / decimal_power_of_ten(place % 9)) % 10u);
}

/* The index-th digit from the top (0 is the leading digit) of a value with digit_count digits (dec9_digit). */
DUAL_HD static inline int decimal_digit(const decimal_t *decimal, int digit_count, int index)
{
    return decimal_digit_from_bottom(decimal, digit_count - 1 - index);
}

/* Writes the digits and a terminator (at least DUAL_DECIMAL_DIGITS + 1 bytes); returns the digit count. */
DUAL_HD static inline int decimal_to_string(const decimal_t *decimal, char *out)
{
    const int digit_count = decimal_digit_count(decimal);
    for (int index = 0; index < digit_count; index++) out[index] = (char)('0' + decimal_digit(decimal, digit_count, index));
    out[digit_count] = '\0';
    return digit_count;
}

#endif
