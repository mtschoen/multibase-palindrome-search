import TriPalChecker.Digits

/-!
# Brute-force scan

`scanBlock start k` tests every integer of `[start, start + 2^k)`. The recursion halves the block, so its depth
is `k` and the kernel can evaluate it with `decide +kernel`.
-/

namespace TriPal

/-- No integer in `[start, start + 2^size)` is a tri-palindrome. -/
def scanBlock (start : Nat) : Nat → Bool
  | 0 => !isTriPalindrome start
  | size + 1 => scanBlock start size && scanBlock (start + 2 ^ size) size

/-- No integer in `[2^low, 2^(low + count))` is a tri-palindrome (blocks `[2^j, 2^(j+1))`). -/
def scanPowerBlocks (low : Nat) : Nat → Bool
  | 0 => true
  | count + 1 => scanBlock (2 ^ low) low && scanPowerBlocks (low + 1) count

end TriPal
