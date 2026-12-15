import TriPalProofs.TreeSound

/-!
# Theorem B: `16 <= n < 2^176`

TRUST BOUNDARY. `noHitsBelow2Pow176` is the only `native_decide` in the project: the Boolean
`noHitsInBitLengths 5 172` is evaluated by compiled code and the result is admitted through the native
computation axiom. Everything else is checked by the kernel.
-/

namespace TriPal

/-- The tree search reports no hits at bit lengths 5 to 176. Evaluated natively. -/
theorem noHitsBelow2Pow176 : noHitsInBitLengths 5 172 = true := by native_decide

/-- Theorem B. -/
theorem noTriPalindrome (n : ℕ) (h1 : 16 ≤ n) (h2 : n < 2 ^ 176) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) :=
  noHitsInBitLengths_sound (first := 5) (count := 172) (by norm_num) noHitsBelow2Pow176 n
    (by simpa using h1) (by simpa using h2)

end TriPal
