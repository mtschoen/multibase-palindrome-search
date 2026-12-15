import TriPalChecker.Scan
import TriPalProofs.DigitsBridge

/-!
# Soundness of the brute-force scan
-/

namespace TriPal

theorem scanBlock_sound (start : ℕ) :
    ∀ size, scanBlock start size = true → ∀ n, start ≤ n → n < start + 2 ^ size → ¬ IsTriPalindrome n
  | 0, h, n, h1, h2 => by
    have : n = start := by simp at h2; omega
    subst this
    simp only [scanBlock, Bool.not_eq_true'] at h
    rw [← isTriPalindrome_iff, h]
    simp
  | size + 1, h, n, h1, h2 => by
    simp only [scanBlock, Bool.and_eq_true] at h
    rw [pow_succ] at h2
    by_cases hn : n < start + 2 ^ size
    · exact scanBlock_sound start size h.1 n h1 hn
    · exact scanBlock_sound (start + 2 ^ size) size h.2 n (by omega) (by omega)

theorem scanPowerBlocks_sound :
    ∀ count low, scanPowerBlocks low count = true →
      ∀ n, 2 ^ low ≤ n → n < 2 ^ (low + count) → ¬ IsTriPalindrome n
  | 0, low, _, n, h1, h2 => by simp at h2; omega
  | count + 1, low, h, n, h1, h2 => by
    simp only [scanPowerBlocks, Bool.and_eq_true] at h
    by_cases hn : n < 2 ^ (low + 1)
    · exact scanBlock_sound (2 ^ low) low h.1 n h1 (by rw [pow_succ] at hn; omega)
    · exact scanPowerBlocks_sound count (low + 1) h.2 n (by omega) (by rwa [show low + 1 + count = low + (count + 1) by omega])

end TriPal
