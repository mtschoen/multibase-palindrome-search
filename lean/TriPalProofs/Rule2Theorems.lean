import TriPalChecker.PlanData
import TriPalProofs.SearchSound

/-!
# Theorems C: hex lengths 24, 64 and 80 with Rule 2

TRUST BOUNDARY. Each `noHitsHex...` theorem below is a `native_decide`: the Boolean `noHitsWithPlans` is
evaluated by compiled code (tasks below depth 8) and admitted through its own native computation axiom. The
plans (`TriPalChecker.PlanData`) are untrusted hints; `noHitsWithPlans_sound` holds for any plan.
-/

namespace TriPal

set_option exponentiation.threshold 512

/-- Native: no hits at bit lengths 93 to 96. -/
theorem noHitsHex24 : noHitsWithPlans planHex24 8 93 4 = true := by native_decide

/-- Native: no hits at bit lengths 253 to 256. -/
theorem noHitsHex64 : noHitsWithPlans planHex64 8 253 4 = true := by native_decide

/-- Native: no hits at bit lengths 317 to 320. -/
theorem noHitsHex80 : noHitsWithPlans planHex80 8 317 4 = true := by native_decide

theorem noTriPalindromeHex24 (n : ℕ) (h1 : 2 ^ 92 ≤ n) (h2 : n < 2 ^ 96) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) :=
  noHitsWithPlans_sound (first := 93) (count := 4) (by norm_num) noHitsHex24 n (by simpa using h1)
    (by simpa using h2)

theorem noTriPalindromeHex64 (n : ℕ) (h1 : 2 ^ 252 ≤ n) (h2 : n < 2 ^ 256) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) :=
  noHitsWithPlans_sound (first := 253) (count := 4) (by norm_num) noHitsHex64 n (by simpa using h1)
    (by simpa using h2)

theorem noTriPalindromeHex80 (n : ℕ) (h1 : 2 ^ 316 ≤ n) (h2 : n < 2 ^ 320) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) :=
  noHitsWithPlans_sound (first := 317) (count := 4) (by norm_num) noHitsHex80 n (by simpa using h1)
    (by simpa using h2)

end TriPal
