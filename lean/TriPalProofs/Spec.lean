import Mathlib.Data.Nat.Digits.Defs

/-!
# Specification

`IsBasePalindrome b n`: the base `b` digits of `n` (Mathlib's `Nat.digits`, little-endian, no leading zeros) read
the same reversed. Everything that is proved is about this definition; the checkers are only means to it.
-/

namespace TriPal

/-- `n` is a palindrome in base `b`. -/
def IsBasePalindrome (b n : ℕ) : Prop :=
  Nat.digits b n = (Nat.digits b n).reverse

/-- `n` is a palindrome in bases 2, 10 and 16. -/
def IsTriPalindrome (n : ℕ) : Prop :=
  IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n

end TriPal
