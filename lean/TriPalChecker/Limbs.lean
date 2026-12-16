/-!
# Fixed-width limb arithmetic (milestone 5)

`L10` is ten limbs `x0 .. x9`, little-endian, in a base the caller passes: `x0 + base * x1 + ... + base^9 * x9`.
The search uses three bases, each with limbs below `2^63` so that every limb is an unboxed scalar `Nat` and no
operation allocates a GMP number:

* `10^18` for the full node value (decimal digits are then read off a limb);
* `2^57` for residues modulo `2^570` (Rule 1);
* `5^12` for residues modulo `5^120` (Rule 2, whose moduli `5^K` divide `5^120`).

The operations are straight-line code on the ten fields, so one operation is one small object allocation.
`TriPalProofs.LimbFacts` proves each against `Nat`: with every limb below the base ("normalized"),

* `add` is addition modulo `base^10`;
* `mul` is multiplication modulo `base^10`;
* `truncate x k p` is `x % (base^k * p)` for `p ∣ base`;
* `lt` is `<` on the values, `isZero` is `= 0`;
* `quotientEq x y k p` is `x / (base^k * p) = y / (base^k * p)`;
* `get x j` is limb `j`.
-/

namespace TriPal

/-- Ten limbs in some base, least significant first. -/
structure L10 where
  x0 : Nat
  x1 : Nat
  x2 : Nat
  x3 : Nat
  x4 : Nat
  x5 : Nat
  x6 : Nat
  x7 : Nat
  x8 : Nat
  x9 : Nat
  deriving Inhabited

namespace L10

def zero : L10 := ⟨0, 0, 0, 0, 0, 0, 0, 0, 0, 0⟩

def toList (x : L10) : List Nat := [x.x0, x.x1, x.x2, x.x3, x.x4, x.x5, x.x6, x.x7, x.x8, x.x9]

/-- Little-endian value of a limb list. -/
def listValue (base : Nat) : List Nat → Nat
  | [] => 0
  | limb :: rest => limb + base * listValue base rest

/-- The value of the limbs (used in proofs and in rare fallback paths). -/
def toNat (base : Nat) (x : L10) : Nat := listValue base x.toList

/-- The ten low limbs of `n` (the value is `n % base^10`). -/
def ofNat (base n : Nat) : L10 :=
  let n1 := n / base
  let n2 := n1 / base
  let n3 := n2 / base
  let n4 := n3 / base
  let n5 := n4 / base
  let n6 := n5 / base
  let n7 := n6 / base
  let n8 := n7 / base
  let n9 := n8 / base
  ⟨n % base, n1 % base, n2 % base, n3 % base, n4 % base, n5 % base, n6 % base, n7 % base, n8 % base, n9 % base⟩

/-- Limb `index` (0 past the top). -/
def get (x : L10) (index : Nat) : Nat :=
  match index with
  | 0 => x.x0
  | 1 => x.x1
  | 2 => x.x2
  | 3 => x.x3
  | 4 => x.x4
  | 5 => x.x5
  | 6 => x.x6
  | 7 => x.x7
  | 8 => x.x8
  | 9 => x.x9
  | _ => 0

/-- Limb of a sum below `2 * base`. -/
@[inline] def sumLimb (base sum : Nat) : Nat := if sum < base then sum else sum - base

/-- Carry of a sum below `2 * base`. -/
@[inline] def sumCarry (base sum : Nat) : Nat := if sum < base then 0 else 1

/-- Addition modulo `base^10` (normalized inputs). -/
def add (base : Nat) (x y : L10) : L10 :=
  let s0 := x.x0 + y.x0 + 0
  let s1 := x.x1 + y.x1 + sumCarry base s0
  let s2 := x.x2 + y.x2 + sumCarry base s1
  let s3 := x.x3 + y.x3 + sumCarry base s2
  let s4 := x.x4 + y.x4 + sumCarry base s3
  let s5 := x.x5 + y.x5 + sumCarry base s4
  let s6 := x.x6 + y.x6 + sumCarry base s5
  let s7 := x.x7 + y.x7 + sumCarry base s6
  let s8 := x.x8 + y.x8 + sumCarry base s7
  let s9 := x.x9 + y.x9 + sumCarry base s8
  ⟨sumLimb base s0, sumLimb base s1, sumLimb base s2, sumLimb base s3, sumLimb base s4, sumLimb base s5,
    sumLimb base s6, sumLimb base s7, sumLimb base s8, sumLimb base s9⟩

/-- Carry propagation of unnormalized limbs `c0 .. c9`, modulo `base^10`. -/
def normalize (base : Nat) (c : L10) : L10 :=
  let t0 := c.x0 + 0
  let t1 := c.x1 + t0 / base
  let t2 := c.x2 + t1 / base
  let t3 := c.x3 + t2 / base
  let t4 := c.x4 + t3 / base
  let t5 := c.x5 + t4 / base
  let t6 := c.x6 + t5 / base
  let t7 := c.x7 + t6 / base
  let t8 := c.x8 + t7 / base
  let t9 := c.x9 + t8 / base
  ⟨t0 % base, t1 % base, t2 % base, t3 % base, t4 % base, t5 % base, t6 % base, t7 % base, t8 % base, t9 % base⟩

/-- The low ten limbs of the product, unnormalized (each below `10 * base^2`). -/
def convolve (a b : L10) : L10 :=
  let c0 := a.x0 * b.x0
  let c1 := a.x0 * b.x1 + a.x1 * b.x0
  let c2 := a.x0 * b.x2 + a.x1 * b.x1 + a.x2 * b.x0
  let c3 := a.x0 * b.x3 + a.x1 * b.x2 + a.x2 * b.x1 + a.x3 * b.x0
  let c4 := a.x0 * b.x4 + a.x1 * b.x3 + a.x2 * b.x2 + a.x3 * b.x1 + a.x4 * b.x0
  let c5 := a.x0 * b.x5 + a.x1 * b.x4 + a.x2 * b.x3 + a.x3 * b.x2 + a.x4 * b.x1 + a.x5 * b.x0
  let c6 := a.x0 * b.x6 + a.x1 * b.x5 + a.x2 * b.x4 + a.x3 * b.x3 + a.x4 * b.x2 + a.x5 * b.x1 + a.x6 * b.x0
  let c7 := a.x0 * b.x7 + a.x1 * b.x6 + a.x2 * b.x5 + a.x3 * b.x4 + a.x4 * b.x3 + a.x5 * b.x2 + a.x6 * b.x1 +
    a.x7 * b.x0
  let c8 := a.x0 * b.x8 + a.x1 * b.x7 + a.x2 * b.x6 + a.x3 * b.x5 + a.x4 * b.x4 + a.x5 * b.x3 + a.x6 * b.x2 +
    a.x7 * b.x1 + a.x8 * b.x0
  let c9 := a.x0 * b.x9 + a.x1 * b.x8 + a.x2 * b.x7 + a.x3 * b.x6 + a.x4 * b.x5 + a.x5 * b.x4 + a.x6 * b.x3 +
    a.x7 * b.x2 + a.x8 * b.x1 + a.x9 * b.x0
  ⟨c0, c1, c2, c3, c4, c5, c6, c7, c8, c9⟩

/-- Multiplication modulo `base^10`. -/
def mul (base : Nat) (a b : L10) : L10 := normalize base (convolve a b)

/-- `x % (base^k * p)`: the limbs below `k`, limb `k` modulo `p`, zeros above. -/
def truncate (x : L10) (k p : Nat) : L10 :=
  match k with
  | 0 => ⟨x.x0 % p, 0, 0, 0, 0, 0, 0, 0, 0, 0⟩
  | 1 => ⟨x.x0, x.x1 % p, 0, 0, 0, 0, 0, 0, 0, 0⟩
  | 2 => ⟨x.x0, x.x1, x.x2 % p, 0, 0, 0, 0, 0, 0, 0⟩
  | 3 => ⟨x.x0, x.x1, x.x2, x.x3 % p, 0, 0, 0, 0, 0, 0⟩
  | 4 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4 % p, 0, 0, 0, 0, 0⟩
  | 5 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4, x.x5 % p, 0, 0, 0, 0⟩
  | 6 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4, x.x5, x.x6 % p, 0, 0, 0⟩
  | 7 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4, x.x5, x.x6, x.x7 % p, 0, 0⟩
  | 8 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4, x.x5, x.x6, x.x7, x.x8 % p, 0⟩
  | 9 => ⟨x.x0, x.x1, x.x2, x.x3, x.x4, x.x5, x.x6, x.x7, x.x8, x.x9 % p⟩
  | _ => x

def isZero (x : L10) : Bool :=
  x.x0 == 0 && x.x1 == 0 && x.x2 == 0 && x.x3 == 0 && x.x4 == 0 && x.x5 == 0 && x.x6 == 0 && x.x7 == 0 &&
    x.x8 == 0 && x.x9 == 0

/-- Lexicographic comparison from the top limb (`<` on normalized values). -/
def lt (x y : L10) : Bool :=
  if x.x9 != y.x9 then decide (x.x9 < y.x9) else
  if x.x8 != y.x8 then decide (x.x8 < y.x8) else
  if x.x7 != y.x7 then decide (x.x7 < y.x7) else
  if x.x6 != y.x6 then decide (x.x6 < y.x6) else
  if x.x5 != y.x5 then decide (x.x5 < y.x5) else
  if x.x4 != y.x4 then decide (x.x4 < y.x4) else
  if x.x3 != y.x3 then decide (x.x3 < y.x3) else
  if x.x2 != y.x2 then decide (x.x2 < y.x2) else
  if x.x1 != y.x1 then decide (x.x1 < y.x1) else
  if x.x0 != y.x0 then decide (x.x0 < y.x0) else false

/-- `x / (base^k * p) = y / (base^k * p)` for normalized limbs and `p ∣ base`: limb `k` agrees after division by
`p` and every limb above `k` agrees. -/
def quotientEq (x y : L10) (k p : Nat) : Bool :=
  match k with
  | 0 => x.x0 / p == y.x0 / p && x.x1 == y.x1 && x.x2 == y.x2 && x.x3 == y.x3 && x.x4 == y.x4 &&
    x.x5 == y.x5 && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 1 => x.x1 / p == y.x1 / p && x.x2 == y.x2 && x.x3 == y.x3 && x.x4 == y.x4 &&
    x.x5 == y.x5 && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 2 => x.x2 / p == y.x2 / p && x.x3 == y.x3 && x.x4 == y.x4 &&
    x.x5 == y.x5 && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 3 => x.x3 / p == y.x3 / p && x.x4 == y.x4 &&
    x.x5 == y.x5 && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 4 => x.x4 / p == y.x4 / p && x.x5 == y.x5 && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 5 => x.x5 / p == y.x5 / p && x.x6 == y.x6 && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 6 => x.x6 / p == y.x6 / p && x.x7 == y.x7 && x.x8 == y.x8 && x.x9 == y.x9
  | 7 => x.x7 / p == y.x7 / p && x.x8 == y.x8 && x.x9 == y.x9
  | 8 => x.x8 / p == y.x8 / p && x.x9 == y.x9
  | 9 => x.x9 / p == y.x9 / p
  | _ => true

end L10

/-! ## The three bases -/

/-- Decimal limbs: `10^18`. -/
def decimalBase : Nat := 1000000000000000000

/-- Binary limbs: `2^57`. -/
def binaryBase : Nat := 144115188075855872

/-- Quinary limbs: `5^12`. -/
def quinaryBase : Nat := 244140625

end TriPal
