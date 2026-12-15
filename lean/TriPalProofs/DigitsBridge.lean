import Mathlib.Data.Nat.Digits.Defs
import TriPalChecker.Digits
import TriPalProofs.Spec

/-!
# The checker's digit functions agree with Mathlib's
-/

namespace TriPal

theorem digitsWithFuel_eq (b : ℕ) (hb : 2 ≤ b) :
    ∀ fuel n, n < 2 ^ fuel → digitsWithFuel b fuel n = Nat.digits b n
  | 0, n, h => by
    have : n = 0 := by simpa using h
    subst this
    simp [digitsWithFuel]
  | fuel + 1, n, h => by
    by_cases hn : n = 0
    · subst hn
      simp [digitsWithFuel]
    · have hdiv : n / b < 2 ^ fuel := by
        rw [Nat.div_lt_iff_lt_mul (by omega)]
        calc n < 2 ^ (fuel + 1) := h
          _ = 2 ^ fuel * 2 := pow_succ 2 fuel
          _ ≤ 2 ^ fuel * b := Nat.mul_le_mul_left _ hb
      simp only [digitsWithFuel, beq_iff_eq, hn, ite_false]
      rw [digitsWithFuel_eq b hb fuel (n / b) hdiv, Nat.digits_def' (by omega) (Nat.pos_of_ne_zero hn)]

theorem digitList_eq (b n : ℕ) (hb : 2 ≤ b) : digitList b n = Nat.digits b n :=
  digitsWithFuel_eq b hb _ n Nat.lt_log2_self

theorem valueOfDigits_eq (b : ℕ) : ∀ l : List ℕ, valueOfDigits b l = Nat.ofDigits b l
  | [] => rfl
  | digit :: rest => by
    simp [valueOfDigits, Nat.ofDigits_cons, valueOfDigits_eq b rest]

theorem isPalindromeIn_iff (b n : ℕ) (hb : 2 ≤ b) :
    isPalindromeIn b n = true ↔ IsBasePalindrome b n := by
  simp [isPalindromeIn, IsBasePalindrome, digitList_eq b n hb]

theorem isTriPalindrome_iff (n : ℕ) : isTriPalindrome n = true ↔ IsTriPalindrome n := by
  simp only [isTriPalindrome, Bool.and_eq_true, isPalindromeIn_iff _ _ (by norm_num : 2 ≤ 16),
    isPalindromeIn_iff _ _ (by norm_num : 2 ≤ 2), isPalindromeIn_iff _ _ (by norm_num : 2 ≤ 10),
    IsTriPalindrome]
  tauto

end TriPal
