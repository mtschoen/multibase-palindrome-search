import TriPalProofs.ScanSound

/-!
# Theorem A: kernel-checked brute force on `[16, 2^16)`

No `native_decide`: the scan is evaluated by the kernel (`decide +kernel`).
-/

namespace TriPal

/-- The scan of `[2^4, 2^16)` reports nothing, evaluated by the kernel. -/
theorem scanBelow65536 : scanPowerBlocks 4 12 = true := by decide +kernel

/-- Positive control: the scan's per-integer test accepts 9 (and the other small tri-palindromes). -/
theorem smallTriPalindromesDetected :
    isTriPalindrome 1 = true ∧ isTriPalindrome 3 = true ∧ isTriPalindrome 5 = true ∧
      isTriPalindrome 7 = true ∧ isTriPalindrome 9 = true := by decide +kernel

/-- Positive control: the scan of `[8, 16)` does report a hit (9). -/
theorem scanBlockReports9 : scanBlock 8 3 = false := by decide +kernel

theorem isTriPalindrome9 : IsTriPalindrome 9 :=
  (isTriPalindrome_iff 9).mp smallTriPalindromesDetected.2.2.2.2

/-- Theorem A. -/
theorem noTriPalindromeKernel (n : ℕ) (h1 : 16 ≤ n) (h2 : n < 2 ^ 16) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) :=
  scanPowerBlocks_sound 12 4 scanBelow65536 n (by simpa using h1) (by simpa using h2)

end TriPal
