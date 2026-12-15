import Mathlib.Data.Nat.Digits.Lemmas
import TriPalProofs.Spec

/-!
# Digit facts about palindromes

Positional consequences of `IsBasePalindrome`, stated with division and remainder so that the tree proof never
touches digit lists.
-/

namespace TriPal

/-- Digit `i` of a base `b` palindrome equals digit `len-1-i`. -/
theorem digit_mirror {b n : ℕ} (hb : 2 ≤ b) (hp : IsBasePalindrome b n) {i : ℕ}
    (hi : i < (Nat.digits b n).length) :
    n / b ^ i % b = n / b ^ ((Nat.digits b n).length - 1 - i) % b := by
  rw [← Nat.getD_digits n i hb, ← Nat.getD_digits n _ hb]
  set l := Nat.digits b n
  have h1 : l.getD i 0 = l.reverse.getD i 0 := by rw [← hp]
  rw [h1, List.getD_eq_getElem?_getD, List.getD_eq_getElem?_getD, List.getElem?_reverse hi]

/-- A positive `n` has `len` digits in base `b` iff `b^(len-1) <= n < b^len`. -/
theorem digits_length_bounds {b n len : ℕ} (hb : 2 ≤ b) (hlen : (Nat.digits b n).length = len) (hn : 0 < n) :
    b ^ (len - 1) ≤ n ∧ n < b ^ len := by
  have hpos : 0 < len := by
    rw [← hlen]
    exact List.length_pos_of_ne_nil (Nat.digits_ne_nil_iff_ne_zero.mpr (by omega))
  constructor
  · exact (Nat.lt_digits_length_iff (by omega) n).mp (by omega)
  · exact (Nat.digits_length_le_iff (by omega) n).mp hlen.le

theorem digits_length_eq_of_bounds {b n len : ℕ} (hb : 2 ≤ b) (h1 : b ^ (len - 1) ≤ n) (h2 : n < b ^ len)
    (hpos : 0 < len) : (Nat.digits b n).length = len := by
  have a := (Nat.digits_length_le_iff (by omega) n).mpr h2
  have c := (Nat.lt_digits_length_iff (by omega) n).mpr h1
  omega

/-- Bit `t` of hex digit `j` is bit `4j+t`. -/
theorem testBit_hexDigit (n j t : ℕ) (ht : t < 4) :
    (n / 16 ^ j % 16).testBit t = n.testBit (4 * j + t) := by
  have h16 : (16 : ℕ) = 2 ^ 4 := by norm_num
  rw [h16, ← pow_mul, Nat.testBit_mod_two_pow, Nat.testBit_div_two_pow]
  simp [ht, Nat.add_comm, Nat.mul_comm]

/-- A decimal palindrome whose integer quotient by `10^e` is `q > 0` ends in the reversed digits of `q`. -/
theorem decimal_suffix {n e q : ℕ} (hp : IsBasePalindrome 10 n) (hq : n / 10 ^ e = q) (hq0 : q ≠ 0) :
    n % 10 ^ (Nat.digits 10 q).length = Nat.ofDigits 10 (Nat.digits 10 q).reverse := by
  set l := Nat.digits 10 n with hl
  have hdrop : n / 10 ^ e = Nat.ofDigits 10 (l.drop e) := Nat.self_div_pow_eq_ofDigits_drop e n (by norm_num)
  have hne : l.drop e ≠ [] := by
    intro h
    rw [h, Nat.ofDigits_nil] at hdrop
    omega
  have hdq : Nat.digits 10 q = l.drop e := by
    rw [← hq, hdrop]
    apply Nat.digits_ofDigits 10 (by norm_num)
    · intro x hx
      exact Nat.digits_lt_base (by norm_num) (List.mem_of_mem_drop hx)
    · intro h
      rw [List.getLast_drop]
      exact Nat.getLast_digit_ne_zero 10 (by
        intro hn0
        rw [hn0] at hl
        simp [hl] at hne)
  have he : e < l.length := by
    by_contra hc
    exact hne (List.drop_eq_nil_of_le (by omega))
  rw [hdq, Nat.self_mod_pow_eq_ofDigits_take _ n (by norm_num)]
  congr 1
  rw [List.length_drop]
  have : l.take (l.length - e) = l.reverse.take (l.length - e) := by rw [← hp]
  rw [this, List.take_reverse]
  congr 2
  omega

end TriPal
