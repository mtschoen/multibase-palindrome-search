/* Fixed-width unsigned integers of 512 bits (16 little-endian 32-bit limbs).
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). His engine keeps state as bn_t words and decimal strings; this
 * header is our own 32-bit-limb version of the bit-set operations his hexdfs
 * applies to lo/hi (OR of set masks, AND-NOT of clear masks) plus small
 * arithmetic used by the plan loader and the tests.
 * Device-safe: no libc, no 128-bit types.
 */
#ifndef DUAL_WIDE_H
#define DUAL_WIDE_H

#include "core.h"

typedef struct {
    uint32_t limb[DUAL_WIDE_LIMBS];
} wide_t;

/* Decimal digits of the largest value (2^512 - 1 has 155) plus terminator. */
#define DUAL_DECIMAL_CAPACITY 160

DUAL_HD static inline void wide_zero(wide_t *value)
{
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) value->limb[index] = 0;
}

DUAL_HD static inline void wide_from_u64(wide_t *value, uint64_t number)
{
    wide_zero(value);
    value->limb[0] = (uint32_t)number;
    value->limb[1] = (uint32_t)(number >> 32);
}

DUAL_HD static inline int wide_is_zero(const wide_t *value)
{
    uint32_t any = 0;
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) any |= value->limb[index];
    return any == 0;
}

/* accumulator += addend; returns the carry out of the top limb. */
DUAL_HD static inline uint32_t wide_add(wide_t *accumulator, const wide_t *addend)
{
    uint64_t carry = 0;
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) {
        const uint64_t sum = (uint64_t)accumulator->limb[index] + addend->limb[index] + carry;
        accumulator->limb[index] = (uint32_t)sum;
        carry = sum >> 32;
    }
    return (uint32_t)carry;
}

/* minuend -= subtrahend; returns the borrow out of the top limb. */
DUAL_HD static inline uint32_t wide_subtract(wide_t *minuend, const wide_t *subtrahend)
{
    uint64_t borrow = 0;
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) {
        const uint64_t difference = (uint64_t)minuend->limb[index] - subtrahend->limb[index] - borrow;
        minuend->limb[index] = (uint32_t)difference;
        borrow = (difference >> 32) & 1;
    }
    return (uint32_t)borrow;
}

DUAL_HD static inline void wide_or(wide_t *target, const wide_t *mask)
{
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) target->limb[index] |= mask->limb[index];
}

/* target &= ~mask */
DUAL_HD static inline void wide_and_not(wide_t *target, const wide_t *mask)
{
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) target->limb[index] &= ~mask->limb[index];
}

/* -1, 0 or 1 as left is below, equal to or above right. */
DUAL_HD static inline int wide_compare(const wide_t *left, const wide_t *right)
{
    for (int index = DUAL_WIDE_LIMBS - 1; index >= 0; index--) {
        if (left->limb[index] != right->limb[index]) return left->limb[index] > right->limb[index] ? 1 : -1;
    }
    return 0;
}

DUAL_HD static inline int wide_get_bit(const wide_t *value, int position)
{
    return (int)((value->limb[position >> 5] >> (position & 31)) & 1u);
}

DUAL_HD static inline void wide_set_bit(wide_t *value, int position)
{
    value->limb[position >> 5] |= (uint32_t)1 << (position & 31);
}

/* value <<= 1; returns the bit shifted out of the top. */
DUAL_HD static inline uint32_t wide_shift_left_one(wide_t *value)
{
    uint32_t carry = 0;
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) {
        const uint32_t next = value->limb[index] >> 31;
        value->limb[index] = (value->limb[index] << 1) | carry;
        carry = next;
    }
    return carry;
}

/* product = low 512 bits of left * right. product must not alias an input. */
DUAL_HD static inline void wide_multiply(wide_t *product, const wide_t *left, const wide_t *right)
{
    wide_zero(product);
    for (int row = 0; row < DUAL_WIDE_LIMBS; row++) {
        uint64_t carry = 0;
        for (int column = 0; row + column < DUAL_WIDE_LIMBS; column++) {
            const uint64_t sum = (uint64_t)product->limb[row + column]
                + (uint64_t)left->limb[column] * right->limb[row] + carry;
            product->limb[row + column] = (uint32_t)sum;
            carry = sum >> 32;
        }
    }
}

/* value = value * factor + addend; returns the overflow out of the top limb. */
DUAL_HD static inline uint32_t wide_multiply_small_add(wide_t *value, uint32_t factor, uint32_t addend)
{
    uint64_t carry = addend;
    for (int index = 0; index < DUAL_WIDE_LIMBS; index++) {
        const uint64_t sum = (uint64_t)value->limb[index] * factor + carry;
        value->limb[index] = (uint32_t)sum;
        carry = sum >> 32;
    }
    return (uint32_t)carry;
}

/* value /= divisor in place; returns the remainder. divisor must be nonzero. */
DUAL_HD static inline uint32_t wide_divide_small(wide_t *value, uint32_t divisor)
{
    uint64_t remainder = 0;
    for (int index = DUAL_WIDE_LIMBS - 1; index >= 0; index--) {
        const uint64_t current = (remainder << 32) | value->limb[index];
        value->limb[index] = (uint32_t)(current / divisor);
        remainder = current % divisor;
    }
    return (uint32_t)remainder;
}

DUAL_HD static inline uint32_t wide_mod_small(const wide_t *value, uint32_t divisor)
{
    uint64_t remainder = 0;
    for (int index = DUAL_WIDE_LIMBS - 1; index >= 0; index--) {
        remainder = (((remainder << 32) | value->limb[index])) % divisor;
    }
    return (uint32_t)remainder;
}

/* Writes the decimal digits and a terminator into out (at least
 * DUAL_DECIMAL_CAPACITY bytes); returns the digit count ("0" is one digit). */
DUAL_HD static inline int wide_to_decimal(const wide_t *value, char *out)
{
    wide_t rest = *value;
    int count = 0;
    while (!wide_is_zero(&rest)) {
        uint32_t chunk = wide_divide_small(&rest, 1000000000u);
        const int last = wide_is_zero(&rest);
        for (int digit = 0; digit < 9 && !(last && chunk == 0); digit++) {
            out[count++] = (char)('0' + chunk % 10);
            chunk /= 10;
        }
    }
    if (count == 0) out[count++] = '0';
    for (int low = 0, high = count - 1; low < high; low++, high--) {
        const char swap = out[low];
        out[low] = out[high];
        out[high] = swap;
    }
    out[count] = '\0';
    return count;
}

/* Parses a decimal string of digits; returns 0 on success, 1 on a bad
 * character, an empty string or overflow of 512 bits. */
DUAL_HD static inline int wide_from_decimal(wide_t *value, const char *text)
{
    wide_zero(value);
    if (text[0] == '\0') return 1;
    for (int index = 0; text[index] != '\0'; index++) {
        if (text[index] < '0' || text[index] > '9') return 1;
        if (wide_multiply_small_add(value, 10, (uint32_t)(text[index] - '0'))) return 1;
    }
    return 0;
}

#endif
