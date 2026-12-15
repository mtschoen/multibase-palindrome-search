/-!
# Digit lists for the executable checker

Core Lean only (no Mathlib), so that the library can be precompiled. `TriPalProofs.DigitsBridge` proves that
`digitList` agrees with Mathlib's `Nat.digits` and `valueOfDigits` with `Nat.ofDigits`.
-/

namespace TriPal

/-- Little-endian base `base` digits of `n`, computed in at most `fuel` steps (structural recursion, so the
kernel can evaluate it). -/
def digitsWithFuel (base : Nat) : Nat → Nat → List Nat
  | 0, _ => []
  | fuel + 1, n => if n == 0 then [] else (n % base) :: digitsWithFuel base fuel (n / base)

/-- Little-endian base `base` digits of `n`; `log2 n + 1` steps of fuel suffice for `base >= 2`. (Fuel `n` would
also do, but every step then subtracts one from a big number.) -/
def digitList (base n : Nat) : List Nat :=
  digitsWithFuel base (Nat.log2 n + 1) n

/-- The value of a little-endian digit list. -/
def valueOfDigits (base : Nat) : List Nat → Nat
  | [] => 0
  | digit :: rest => digit + base * valueOfDigits base rest

/-- `n` reads the same forwards and backwards in base `base`. -/
def isPalindromeIn (base n : Nat) : Bool :=
  let digits := digitList base n
  digits == digits.reverse

/-- `n` is a palindrome in bases 16, 2 and 10 (hex first: it rejects most integers soonest). -/
def isTriPalindrome (n : Nat) : Bool :=
  isPalindromeIn 16 n && isPalindromeIn 2 n && isPalindromeIn 10 n

end TriPal
