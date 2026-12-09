/* Residues modulo N = 5^K (K <= 109, so N < 2^253) in 256 bits, with
 * Montgomery multiplication for R = 2^256.
 *
 * Method from MuditAtrey, https://github.com/MuditAtrey/palindromes-2-10-16
 * (MIT). Transliterated from u256_mont (Montgomery product), mod_reduce
 * (reduce a multi-word integer by Horner steps) and u256_addmod/u256_submod in
 * engine/src/search.c. Differences: 32-bit limbs with 64-bit products instead
 * of 64-bit limbs with unsigned __int128, always eight limbs (R = 2^256, where
 * he uses R = 2^(64*nl) for the smallest nl that fits), and mod_reduce is done
 * by two Montgomery products per 256-bit half rather than word-wise Horner.
 * Device-safe: no libc.
 *
 * Convention: a residue_t holds a plain value below N or the Montgomery form
 * x*R mod N; the caller tracks which. residue_add_mod/residue_sub_mod work on
 * either (they are linear). montgomery_multiply(a, b) = a*b/R mod N.
 */
#ifndef DUAL_MONTGOMERY_H
#define DUAL_MONTGOMERY_H

#include "wide.h"

typedef struct {
    uint32_t limb[DUAL_RESIDUE_LIMBS];
} residue_t;

typedef struct {
    residue_t modulus;     /* N = 5^exponent */
    residue_t one;         /* R mod N: the Montgomery form of 1 */
    residue_t r_squared;   /* R^2 mod N */
    uint32_t n0;           /* -N^-1 mod 2^32 */
    int exponent;
} montgomery_context;

DUAL_HD static inline int residue_compare(const residue_t *left, const residue_t *right)
{
    for (int index = DUAL_RESIDUE_LIMBS - 1; index >= 0; index--) {
        if (left->limb[index] != right->limb[index]) return left->limb[index] > right->limb[index] ? 1 : -1;
    }
    return 0;
}

DUAL_HD static inline int residue_is_zero(const residue_t *value)
{
    uint32_t any = 0;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) any |= value->limb[index];
    return any == 0;
}

/* accumulator += addend; returns the carry out of the top limb. */
DUAL_HD static inline uint32_t residue_add_raw(residue_t *accumulator, const residue_t *addend)
{
    uint64_t carry = 0;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) {
        const uint64_t sum = (uint64_t)accumulator->limb[index] + addend->limb[index] + carry;
        accumulator->limb[index] = (uint32_t)sum;
        carry = sum >> 32;
    }
    return (uint32_t)carry;
}

/* minuend -= subtrahend; returns the borrow out of the top limb. */
DUAL_HD static inline uint32_t residue_subtract_raw(residue_t *minuend, const residue_t *subtrahend)
{
    uint64_t borrow = 0;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) {
        const uint64_t difference = (uint64_t)minuend->limb[index] - subtrahend->limb[index] - borrow;
        minuend->limb[index] = (uint32_t)difference;
        borrow = (difference >> 32) & 1;
    }
    return (uint32_t)borrow;
}

/* (left + right) mod N for inputs below N (u256_addmod). N < 2^253, so the sum cannot wrap. */
DUAL_HD static inline residue_t residue_add_mod(const montgomery_context *context, const residue_t *left,
                                                const residue_t *right)
{
    residue_t sum = *left;
    residue_add_raw(&sum, right);
    if (residue_compare(&sum, &context->modulus) >= 0) residue_subtract_raw(&sum, &context->modulus);
    return sum;
}

/* (left - right) mod N for inputs below N (u256_submod). */
DUAL_HD static inline residue_t residue_sub_mod(const montgomery_context *context, const residue_t *left,
                                                const residue_t *right)
{
    residue_t difference = *left;
    if (residue_subtract_raw(&difference, right)) residue_add_raw(&difference, &context->modulus);
    return difference;
}

/* a * b / R mod N (u256_mont, CIOS form). Requires b below N; a may be any 256-bit value. */
DUAL_HD static inline residue_t montgomery_multiply(const montgomery_context *context, const residue_t *left,
                                                    const residue_t *right)
{
    uint32_t accumulator[DUAL_RESIDUE_LIMBS + 2];
    for (int index = 0; index < DUAL_RESIDUE_LIMBS + 2; index++) accumulator[index] = 0;
    for (int row = 0; row < DUAL_RESIDUE_LIMBS; row++) {
        uint64_t carry = 0;
        for (int column = 0; column < DUAL_RESIDUE_LIMBS; column++) {
            const uint64_t sum = (uint64_t)accumulator[column] + (uint64_t)left->limb[column] * right->limb[row] + carry;
            accumulator[column] = (uint32_t)sum;
            carry = sum >> 32;
        }
        uint64_t top = (uint64_t)accumulator[DUAL_RESIDUE_LIMBS] + carry;
        accumulator[DUAL_RESIDUE_LIMBS] = (uint32_t)top;
        accumulator[DUAL_RESIDUE_LIMBS + 1] = (uint32_t)(top >> 32);
        const uint32_t factor = accumulator[0] * context->n0;
        carry = ((uint64_t)factor * context->modulus.limb[0] + accumulator[0]) >> 32;
        for (int column = 1; column < DUAL_RESIDUE_LIMBS; column++) {
            const uint64_t sum = (uint64_t)accumulator[column] + (uint64_t)factor * context->modulus.limb[column] + carry;
            accumulator[column - 1] = (uint32_t)sum;
            carry = sum >> 32;
        }
        top = (uint64_t)accumulator[DUAL_RESIDUE_LIMBS] + carry;
        accumulator[DUAL_RESIDUE_LIMBS - 1] = (uint32_t)top;
        accumulator[DUAL_RESIDUE_LIMBS] = accumulator[DUAL_RESIDUE_LIMBS + 1] + (uint32_t)(top >> 32);
    }
    residue_t result;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) result.limb[index] = accumulator[index];
    if (accumulator[DUAL_RESIDUE_LIMBS] || residue_compare(&result, &context->modulus) >= 0) {
        residue_subtract_raw(&result, &context->modulus);
    }
    return result;
}

/* Plain value (any 256 bits) to Montgomery form. */
DUAL_HD static inline residue_t residue_from_plain(const montgomery_context *context, const residue_t *plain)
{
    return montgomery_multiply(context, plain, &context->r_squared);
}

/* Montgomery form back to the plain value in [0, N). */
DUAL_HD static inline residue_t residue_to_plain(const montgomery_context *context, const residue_t *form)
{
    residue_t unit;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) unit.limb[index] = index == 0;
    return montgomery_multiply(context, form, &unit);
}

/* Reduces a 512-bit value mod N and returns it in Montgomery form (replaces mod_reduce).
 * value = high * 2^256 + low, so value*R = mont(mont(high, R^2), R^2) + mont(low, R^2). */
DUAL_HD static inline residue_t residue_from_wide(const montgomery_context *context, const wide_t *value)
{
    residue_t low, high;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) {
        low.limb[index] = value->limb[index];
        high.limb[index] = value->limb[index + DUAL_RESIDUE_LIMBS];
    }
    residue_t high_form = montgomery_multiply(context, &high, &context->r_squared);
    high_form = montgomery_multiply(context, &high_form, &context->r_squared);
    const residue_t low_form = montgomery_multiply(context, &low, &context->r_squared);
    return residue_add_mod(context, &high_form, &low_form);
}

/* Builds the context for N = 5^exponent. Returns 0, or 1 when exponent is outside 1..109. */
DUAL_HD static inline int montgomery_init(montgomery_context *context, int exponent_k)
{
    if (exponent_k < 1 || exponent_k > DUAL_MAX_EXPONENT) return 1;
    context->exponent = exponent_k;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) context->modulus.limb[index] = index == 0;
    for (int power = 0; power < exponent_k; power++) {
        uint64_t carry = 0;
        for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) {
            const uint64_t product = (uint64_t)context->modulus.limb[index] * 5u + carry;
            context->modulus.limb[index] = (uint32_t)product;
            carry = product >> 32;
        }
    }
    uint32_t inverse = context->modulus.limb[0];          /* correct to 3 bits for odd N */
    for (int step = 0; step < 5; step++) inverse *= 2u - context->modulus.limb[0] * inverse;
    context->n0 = (uint32_t)0 - inverse;
    /* R mod N and R^2 mod N by repeated doubling of 1 (no division needed). */
    residue_t value;
    for (int index = 0; index < DUAL_RESIDUE_LIMBS; index++) value.limb[index] = index == 0;
    for (int doubling = 0; doubling < 2 * 32 * DUAL_RESIDUE_LIMBS; doubling++) {
        value = residue_add_mod(context, &value, &value);
        if (doubling == 32 * DUAL_RESIDUE_LIMBS - 1) context->one = value;
    }
    context->r_squared = value;
    return 0;
}

#endif
