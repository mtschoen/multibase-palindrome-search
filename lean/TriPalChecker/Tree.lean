import TriPalChecker.Digits

/-!
# Pruned search tree over hex digit pairs

For a bit length `bits` (integers in `[2^(bits-1), 2^bits)`), the hex length is `hexLength = ceil(bits/4)` and
`padding = 4 * hexLength - bits`. A node at `depth` has fixed the hex digits `0..depth-1` and, by the hex mirror,
the digits `hexLength-depth..hexLength-1`. It is stored as two numbers:

* `low`, the value of the low fixed digits (for a candidate `n`, `n % 16^depth`);
* `top`, the value of the high fixed digits (for a candidate `n`, `n / 16^(hexLength-depth)`).

* `previous`, the hex digit at position `depth-1` (0 at the root).

A child appends one hex digit `digit` at position `depth` (and its mirror copy at `hexLength-1-depth`). It is
examined (counted as a node) only if its bits are consistent with the binary mirror: every bit of the new high
copy either is padding (must be 0) or mirrors a bit of the new low digits, which lies in `digit` or `previous`. At
depth 0 the digit must also have its top bit set (exact bit length). These are the viable digits of the orbit construction
(docs/VERIFICATION.md, Lemma A), so the tree has the same shape as `experiments/dual_lattice/proof_checks.py`.

A non-leaf child is discarded by the 2-adic test (Rule 1) and a leaf by the full palindrome test (Rule 4). The
checker is untrusted: `TriPalProofs.TreeSound` proves that every tri-palindrome of the bit length is in `hits`.
-/

namespace TriPal

/-- Result of a search: surviving leaves and the number of examined nodes. -/
structure Tally where
  hits : List Nat
  nodes : Nat
  deriving Repr

def Tally.empty : Tally := ⟨[], 0⟩

def Tally.append (first second : Tally) : Tally :=
  ⟨first.hits ++ second.hits, first.nodes + second.nodes⟩

def Tally.sum : List Tally → Tally
  | [] => Tally.empty
  | tally :: rest => tally.append (Tally.sum rest)

/-- Per bit length constants. -/
structure Shape where
  bits : Nat
  hexLength : Nat
  padding : Nat
  depthMax : Nat

def Shape.ofBits (bits : Nat) : Shape :=
  let hexLength := (bits + 3) / 4
  ⟨bits, hexLength, 4 * hexLength - bits, (hexLength + 1) / 2⟩

/-- Bit `position` of the low digits after the child, for `position >= 4 * depth - 4`: it lies in the new digit
(hex position `depth`) or in `previous` (hex position `depth - 1`). -/
def lowBitAt (depth digit previous position : Nat) : Bool :=
  if 4 * depth ≤ position then digit.testBit (position - 4 * depth)
  else previous.testBit (position + 4 - 4 * depth)

/-- Every bit of the high copy of `digit` (hex position `hexLength-1-depth`) is padding and zero, or equals its
binary mirror. The mirror of bit `t` of that copy is bit `4 * depth + 3 - padding - t`, inside the new digit or
the previous one. -/
def mirrorBitsAgree (shape : Shape) (depth digit previous : Nat) : Bool :=
  (List.range 4).all fun bitIndex =>
    let site := 4 * (shape.hexLength - 1 - depth) + bitIndex
    if shape.bits ≤ site then !digit.testBit bitIndex
    else digit.testBit bitIndex == lowBitAt depth digit previous (shape.bits - 1 - site)

/-- The child is examined: binary mirror consistency, and at depth 0 the exact bit length. -/
def childViable (shape : Shape) (depth digit previous : Nat) : Bool :=
  (depth != 0 || decide (2 ^ (3 - shape.padding) ≤ digit)) && mirrorBitsAgree shape depth digit previous

/-- `count` copies of `digit` in base 16. -/
def repeatDigit (digit : Nat) : Nat → Nat
  | 0 => 0
  | count + 1 => digit + 16 * repeatDigit digit count

/-- Largest possible value of the unfixed middle digits once `fixed` digits are fixed at each end. Each hex digit
of a binary and hex palindrome is below `2^(4 - padding)`. Closed form of
`16^fixed * repeatDigit (2^(4 - padding) - 1) (hexLength - 2 * fixed)` (`TriPalProofs.TreeSound.middleWidth_eq`). -/
def middleWidth (shape : Shape) (fixed : Nat) : Nat :=
  16 ^ fixed * ((2 ^ (4 - shape.padding) - 1) * (16 ^ (shape.hexLength - 2 * fixed) - 1) / 15)

/-- The first exponent `e >= start` (within `fuel` tries) with `low / 10^e = high / 10^e > 0`. -/
def commonExponent (low high : Nat) : Nat → Nat → Option Nat
  | 0, _ => none
  | fuel + 1, exponent =>
    let quotient := low / 10 ^ exponent
    if quotient == high / 10 ^ exponent then
      (if quotient == 0 then none else some exponent)
    else commonExponent low high fuel (exponent + 1)

/-- Rule 1. The child's interval is `[low, low + middleWidth]`. If its integers share the decimal prefix
`q = low / 10^e`, a decimal palindrome among them is congruent to the reversal of `q` modulo `10^(digits of q)`,
and to `lowNext` modulo `16^fixed`. Prune when the two disagree modulo `2^min(...)`.

The search for `e` starts at `floor(0.3 * log2 width)`, which is below the decimal digit count of the width, and
gets enough fuel to pass the decimal digit count of `high`, so it finds the smallest such `e` (the same prefix as
the C code's `search_shared_prefix`). Soundness does not depend on either choice: any `e` it returns is checked. -/
def twoAdicPrune (shape : Shape) (fixed lowNext topNext : Nat) : Bool :=
  let low := topNext * 16 ^ (shape.hexLength - fixed) + lowNext
  let width := middleWidth shape fixed
  let high := low + width
  match commonExponent low high (Nat.log2 high / 3 + 3) (Nat.log2 width * 3 / 10) with
  | none => false
  | some exponent =>
    let prefixDigits := digitList 10 (low / 10 ^ exponent)
    let compared := min prefixDigits.length (4 * fixed)
    valueOfDigits 10 prefixDigits.reverse % 2 ^ compared != lowNext % 2 ^ compared

/-- If `10^exponent <= n < 10^(exponent+1)`, the last decimal digit of `n` equals the leading one. -/
def lastDigitMatchesLeading (n exponent : Nat) : Bool :=
  !(decide (10 ^ exponent ≤ n) && decide (n < 10 ^ (exponent + 1))) || n % 10 == n / 10 ^ exponent

/-- Cheap leaf filter: a decimal palindrome's last digit equals its leading digit. The leading digit's exponent is
`floor(log10 n)`, which is `e` or `e + 1` for `e = floor(floor(log2 n) * 0.30103)`. -/
def leafQuickTest (n : Nat) : Bool :=
  let exponent := Nat.log2 n * 30103 / 100000
  lastDigitMatchesLeading n exponent && lastDigitMatchesLeading n (exponent + 1)

/-- The leaf value once `fixed` (= depthMax) digits are fixed at each end. -/
def leafValue (shape : Shape) (fixed lowNext topNext : Nat) : Nat :=
  topNext * 16 ^ (shape.hexLength - fixed) + lowNext % 16 ^ (shape.hexLength - fixed)

/-- Search below a node at `depth` with `remaining = depthMax - depth` levels left. -/
def visit (shape : Shape) : Nat → Nat → Nat → Nat → Nat → Tally
  | 0, _, _, _, _ => Tally.empty
  | remaining + 1, depth, low, top, previous =>
    let scale := 16 ^ depth
    Tally.sum ((List.range 16).map fun digit =>
      if childViable shape depth digit previous then
        let lowNext := low + digit * scale
        let topNext := digit + 16 * top
        if remaining == 0 then
          let value := leafValue shape (depth + 1) lowNext topNext
          ⟨if leafQuickTest value && isPalindromeIn 10 value && isTriPalindrome value then [value] else [], 1⟩
        else if twoAdicPrune shape (depth + 1) lowNext topNext then ⟨[], 1⟩
        else
          let below := visit shape remaining (depth + 1) lowNext topNext digit
          ⟨below.hits, below.nodes + 1⟩
      else Tally.empty)

/-- Search one bit length. -/
def searchBitLength (bits : Nat) : Tally :=
  let shape := Shape.ofBits bits
  visit shape shape.depthMax 0 0 0 0

/-- No hits at any bit length in `[first, first + count)`. -/
def noHitsInBitLengths (first count : Nat) : Bool :=
  (List.range' first count).all fun bits => (searchBitLength bits).hits.isEmpty

end TriPal
