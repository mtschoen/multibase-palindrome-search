import TriPalChecker.Search
import TriPalChecker.Limbs

/-!
# The child step on fixed-width limbs (milestone 5)

The same search as `Tables.visitFast`, with no big-number arithmetic on the common path. A node carries:

* its value `V` in decimal limbs (`10^18`, exact: `V < 2^512 < 10^180`), so the decimal prefix exponent and the new
  prefix digits are read off limbs;
* instead of the reversed prefix `R` itself, the two residues `(R - V) mod 2^570` (binary limbs, for Rule 1) and
  `(R - V) mod 5^120` (quinary limbs, for Rule 2, whose moduli `5^K` divide `5^120`).

A child adds table entries to all three: `digit * pairWeight` to `V` and its negation to the residues, and for each
new prefix digit `d` at reversed position `j`, `d * 10^j` to the residues. Rule 1 asks whether `R - V` vanishes
modulo `2^m`, Rule 2 truncates the quinary residue to `5^K` and multiplies by the window multipliers in limbs.

Rare cases (leaves, a prefix rebuilt from scratch, more than the table covers) fall back to `Nat`. The limb search
runs only when `LimbTables.ok` holds (at most 512 bits, every plan exponent at most 110); otherwise `visitEntry`
runs `visitFast`. `TriPalProofs.LimbEquality` proves `visitEntry = visitFast`.
-/

namespace TriPal

/-- `2^570`, the binary residue modulus. -/
def binaryModulus : Nat := binaryBase ^ 10

/-- `5^120`, the quinary residue modulus. -/
def quinaryModulus : Nat := quinaryBase ^ 10

/-! ## Tables -/

/-- `[f 0, ..., f (count-1)]` stored as one array of scalars per limb position. Reading an entry builds a fresh
`L10` from scalars, so threads sharing the table never touch a shared object's reference count. (The `size` field
also keeps the compiler from reusing this ten-field cell for the ten-field result, which would take ownership of
the shared table.) -/
structure LimbColumns where
  size : Nat
  c0 : Array Nat
  c1 : Array Nat
  c2 : Array Nat
  c3 : Array Nat
  c4 : Array Nat
  c5 : Array Nat
  c6 : Array Nat
  c7 : Array Nat
  c8 : Array Nat
  c9 : Array Nat

def limbTable (f : Nat → L10) (count : Nat) : LimbColumns :=
  let entries := (List.range count).map f
  ⟨count, (entries.map (·.x0)).toArray, (entries.map (·.x1)).toArray, (entries.map (·.x2)).toArray,
    (entries.map (·.x3)).toArray, (entries.map (·.x4)).toArray, (entries.map (·.x5)).toArray,
    (entries.map (·.x6)).toArray, (entries.map (·.x7)).toArray, (entries.map (·.x8)).toArray,
    (entries.map (·.x9)).toArray⟩

/-- Entry `index` of a `limbTable f`, or `f index` past its end. -/
@[inline] def limbLookup (table : LimbColumns) (index : Nat) (f : Nat → L10) : L10 :=
  if index < table.size then
    ⟨table.c0.getD index 0, table.c1.getD index 0, table.c2.getD index 0, table.c3.getD index 0,
      table.c4.getD index 0, table.c5.getD index 0, table.c6.getD index 0, table.c7.getD index 0,
      table.c8.getD index 0, table.c9.getD index 0⟩
  else f index

/-- Entry `index` of a `limbTable`, or zero past its end. -/
@[inline] def limbGet (table : LimbColumns) (index : Nat) : L10 := limbLookup table index fun _ => L10.zero

/-- The Nat window entry of `digit` (`WindowDigit`). -/
def windowEntry (window : Window) (digit : Nat) : WindowDigit := window.digitTable.getD digit ⟨0, 0, false, 0⟩

/-- A window in quinary limbs, with its per-digit entries (`WindowDigit`) as scalar columns. The bound is clamped to
the modulus: a window whose bound is at least the modulus never fires, clamped or not. -/
structure LWindow where
  lambda : L10
  shift : L10
  bound : L10
  terms : LimbColumns
  highs : LimbColumns
  lows : LimbColumns
  wraps : Array Bool

def LWindow.build (modulus : Nat) (window : Window) : LWindow :=
  let bound := min window.bound modulus
  let high := fun digit => bound + (windowEntry window digit).term
  ⟨L10.ofNat quinaryBase window.lambda, L10.ofNat quinaryBase window.shift, L10.ofNat quinaryBase bound,
    limbTable (fun digit => L10.ofNat quinaryBase (windowEntry window digit).term) 16,
    limbTable (fun digit => L10.ofNat quinaryBase (high digit)) 16,
    limbTable (fun digit => L10.ofNat quinaryBase (high digit - modulus)) 16,
    ((List.range 16).map fun digit => decide (high digit < modulus)).toArray⟩

/-- A level's windows in quinary limbs; the modulus `5^K` is `quinaryBase^limbCount * partialModulus`. -/
structure LCert where
  cert : LevelCert
  limbCount : Nat
  partialModulus : Nat
  /-- The first `fastWindowCount` windows (tested with per-node values). -/
  fastWindows : List LWindow
  /-- The other windows. -/
  slowWindows : List LWindow
  /-- `modulus - digit * pairWeight mod modulus` per digit. -/
  negTerms : LimbColumns

def LCert.build (cert : LevelCert) : LCert :=
  let windows := cert.windows.map (LWindow.build cert.modulus)
  ⟨cert, cert.exponent / 12, 5 ^ (cert.exponent % 12), windows.take fastWindowCount, windows.drop fastWindowCount,
    limbTable (fun digit => L10.ofNat quinaryBase (cert.modulus - cert.digitTerms.getD digit 0)) 16⟩

structure LimbTables where
  tables : Tables
  /-- Bit length at most 512 and every plan exponent at most 110: the limb search is exact. -/
  ok : Bool
  certTable : Array (Option LCert)
  /-- Index `(depth * 16 + previous) * 16 + digit`: `childViable`. -/
  viable : Array Bool
  /-- Index `depth * 16 + digit`: `digit * pairWeight depth` in decimal limbs. -/
  steps : LimbColumns
  /-- Index `depth * 16 + digit`: `-(digit * pairWeight depth)` modulo `2^570`, binary limbs. -/
  negSteps2 : LimbColumns
  /-- The same modulo `5^120`, quinary limbs. -/
  negSteps5 : LimbColumns
  /-- Index `fixed`: `middleWidth fixed` in decimal limbs. -/
  widths : LimbColumns
  /-- Index `position * 10 + digit`: `digit * 10^position` modulo `2^570`, binary limbs. -/
  digitPowers2 : LimbColumns
  /-- The same modulo `5^120`, quinary limbs. -/
  digitPowers5 : LimbColumns
  /-- `10^r` for `r < 18`. -/
  smallPowers10 : Array Nat
  /-- `2^r` for `r < 57`. -/
  smallPowers2 : Array Nat

def stepValue (shape : Shape) (index : Nat) : L10 :=
  L10.ofNat decimalBase (index % 16 * pairWeight shape (index / 16))

def negStep2 (shape : Shape) (index : Nat) : L10 :=
  L10.ofNat binaryBase (binaryModulus - index % 16 * pairWeight shape (index / 16) % binaryModulus)

def negStep5 (shape : Shape) (index : Nat) : L10 :=
  L10.ofNat quinaryBase (quinaryModulus - index % 16 * pairWeight shape (index / 16) % quinaryModulus)

def widthValue (shape : Shape) (fixed : Nat) : L10 := L10.ofNat decimalBase (middleWidth shape fixed)

def digitPower2 (index : Nat) : L10 := L10.ofNat binaryBase (index % 10 * 10 ^ (index / 10))

def digitPower5 (index : Nat) : L10 := L10.ofNat quinaryBase (index % 10 * 10 ^ (index / 10))

def certLookup (tables : Tables) (depth : Nat) : Option LCert :=
  (tables.certs.find? fun entry => entry.1 == depth).map fun entry => LCert.build entry.2

def LimbTables.build (tables : Tables) : LimbTables :=
  let shape := tables.shape
  let positions := shape.bits / 3 + 8
  ⟨tables, decide (shape.bits ≤ 512) && tables.certs.all (fun entry => decide (entry.2.exponent ≤ 110)),
    ((List.range (shape.depthMax + 1)).map (certLookup tables)).toArray,
    ((List.range (256 * (shape.depthMax + 1))).map fun index =>
      childViable shape (index / 256) (index % 16) (index / 16 % 16)).toArray,
    limbTable (stepValue shape) (16 * (shape.depthMax + 1)),
    limbTable (negStep2 shape) (16 * (shape.depthMax + 1)),
    limbTable (negStep5 shape) (16 * (shape.depthMax + 1)),
    limbTable (widthValue shape) (shape.depthMax + 2),
    limbTable digitPower2 (10 * positions), limbTable digitPower5 (10 * positions),
    tableOf (10 ^ ·) 18, tableOf (2 ^ ·) 57⟩

@[inline] def LimbTables.certAt (limbs : LimbTables) (depth : Nat) : Option LCert :=
  match limbs.certTable[depth]? with
  | some entry => entry
  | none => certLookup limbs.tables depth

@[inline] def LimbTables.isViable (limbs : LimbTables) (depth previous digit : Nat) : Bool :=
  if previous < 16 && digit < 16 then
    match limbs.viable[(depth * 16 + previous) * 16 + digit]? with
    | some viable => viable
    | none => childViable limbs.tables.shape depth digit previous
  else childViable limbs.tables.shape depth digit previous

@[inline] def LimbTables.step (limbs : LimbTables) (depth digit : Nat) : L10 :=
  limbLookup limbs.steps (depth * 16 + digit) (stepValue limbs.tables.shape)
@[inline] def LimbTables.negStep2 (limbs : LimbTables) (depth digit : Nat) : L10 :=
  limbLookup limbs.negSteps2 (depth * 16 + digit) (TriPal.negStep2 limbs.tables.shape)
@[inline] def LimbTables.negStep5 (limbs : LimbTables) (depth digit : Nat) : L10 :=
  limbLookup limbs.negSteps5 (depth * 16 + digit) (TriPal.negStep5 limbs.tables.shape)
@[inline] def LimbTables.width (limbs : LimbTables) (fixed : Nat) : L10 :=
  limbLookup limbs.widths fixed (widthValue limbs.tables.shape)
@[inline] def LimbTables.digitPower2 (limbs : LimbTables) (position digit : Nat) : L10 :=
  limbLookup limbs.digitPowers2 (position * 10 + digit) TriPal.digitPower2
@[inline] def LimbTables.digitPower5 (limbs : LimbTables) (position digit : Nat) : L10 :=
  limbLookup limbs.digitPowers5 (position * 10 + digit) TriPal.digitPower5
@[inline] def LimbTables.power10 (limbs : LimbTables) (exponent : Nat) : Nat :=
  limbs.smallPowers10.getD exponent (10 ^ exponent)
@[inline] def LimbTables.power2 (limbs : LimbTables) (exponent : Nat) : Nat :=
  limbs.smallPowers2.getD exponent (2 ^ exponent)

/-! ## Nodes -/

/-- A prefix: exponent and digit count as in `Prefix`, and the residues of `R - V` (`R` the reversed prefix, `V`
the node value). -/
structure LPrefix where
  exponent : Nat
  length : Nat
  residue2 : L10
  residue5 : L10

structure LNode where
  depth : Nat
  previous : Nat
  value : L10
  prefixInfo : Option LPrefix

inductive LOutcome where
  | skip
  | leaf (hit : Option Nat)
  | pruned
  | descend (child : LNode)

def LOutcome.count (outcome : LOutcome) (below : LNode → Count) : Count :=
  match outcome with
  | .skip => Count.empty
  | .leaf (some value) => ⟨[value], 1, 0⟩
  | .leaf none => ⟨[], 1, 1⟩
  | .pruned => ⟨[], 1, 1⟩
  | .descend child =>
    let result := below child
    ⟨result.hits, result.nodes + 1, result.prunes⟩

/-- The residues of `R - V` from `Nat`. -/
def residuesOf (reversed value : Nat) : L10 × L10 :=
  (L10.ofNat binaryBase (reversed + (binaryModulus - value % binaryModulus)),
    L10.ofNat quinaryBase (reversed + (quinaryModulus - value % quinaryModulus)))

/-- A `Node` in limb form. -/
def LimbTables.enter (limbs : LimbTables) (node : Node) : LNode :=
  let value := limbs.tables.nodeValue node
  ⟨node.depth, node.previous, L10.ofNat decimalBase value, node.prefixInfo.map fun info =>
    let residues := residuesOf info.reversed value
    ⟨info.exponent, info.length, residues.1, residues.2⟩⟩

/-! ## Rule 2 -/

/-- `windowFiresFast` on limbs, for the window's entry of `digit`. -/
@[inline] def windowFiresLimbs (fixedPart : L10) (window : LWindow) (digit : Nat) : Bool :=
  if fixedPart.lt (limbGet window.terms digit) then window.wraps.getD digit false || (limbGet window.lows digit).lt fixedPart
  else (limbGet window.highs digit).lt fixedPart

/-- `(lambda * value + shift) mod 5^K`. -/
@[inline] def LCert.affine (cert : LCert) (window : LWindow) (value : L10) : L10 :=
  (L10.add quinaryBase (L10.mul quinaryBase window.lambda value) window.shift).truncate cert.limbCount
    cert.partialModulus

/-- `rule2Base` in limbs: the level, `start = (R - V) mod 5^K` and the first windows paired with their
`(lambda * start + shift) mod 5^K`. -/
def LimbTables.rule2Base (limbs : LimbTables) (node : LNode) : Option (LCert × L10 × List (LWindow × L10)) :=
  match node.prefixInfo, limbs.certAt node.depth with
  | some info, some cert =>
    if cert.cert.exponent ≤ info.length then
      let start := info.residue5.truncate cert.limbCount cert.partialModulus
      some (cert, start, cert.fastWindows.map fun window => (window, cert.affine window start))
    else none
  | _, _ => none

def rule2Limbs (base : Option (LCert × L10 × List (LWindow × L10))) (digit : Nat) : Bool :=
  match base with
  | none => false
  | some (cert, start, pairs) =>
    pairs.any (fun (window, fixedPart) => windowFiresLimbs fixedPart window digit) ||
      let target := (L10.add quinaryBase start (limbGet cert.negTerms digit)).truncate cert.limbCount
        cert.partialModulus
      cert.slowWindows.any fun window => window.bound.lt (cert.affine window target)

/-! ## Decimal prefix -/

/-- Decimal digit `position` of a value in decimal limbs. -/
@[inline] def LimbTables.digitAt (limbs : LimbTables) (value : L10) (position : Nat) : Nat :=
  value.get (position / 18) / limbs.power10 (position % 18) % 10

/-- `value / 10^exponent = other / 10^exponent`. -/
@[inline] def LimbTables.quotientEq (limbs : LimbTables) (value other : L10) (exponent : Nat) : Bool :=
  value.quotientEq other (exponent / 18) (limbs.power10 (exponent % 18))

/-- `commonExponentQuotient` on decimal limbs (the quotient itself is never needed). -/
def LimbTables.commonExponent (limbs : LimbTables) (low high : L10) : Nat → Nat → Option Nat
  | 0, _ => none
  | fuel + 1, exponent =>
    if limbs.quotientEq low high exponent then
      (if limbs.quotientEq low L10.zero exponent then none else some exponent)
    else limbs.commonExponent low high fuel (exponent + 1)

/-- Add `digit * 10^(length + count - 1 - i)` for the `count` digits of `low` from `position` on (digit `i` at
`position + i`): the residues of `R + 10^length * rev(new digits)`. -/
def LimbTables.extend (limbs : LimbTables) (low : L10) (length : Nat) :
    L10 → L10 → Nat → Nat → L10 × L10
  | residue2, residue5, _, 0 => (residue2, residue5)
  | residue2, residue5, position, count + 1 =>
    let digit := limbs.digitAt low position
    limbs.extend low length (L10.add binaryBase residue2 (limbs.digitPower2 (length + count) digit))
      (L10.add quinaryBase residue5 (limbs.digitPower5 (length + count) digit)) (position + 1) count

/-- A prefix rebuilt from scratch (rare): through `Nat`. -/
def LimbTables.fullPrefix (limbs : LimbTables) (exponent : Nat) (low : L10) : LPrefix :=
  let value := low.toNat decimalBase
  let full := TriPal.fullPrefix exponent (value / limbs.tables.power10 exponent)
  let residues := residuesOf full.reversed value
  ⟨exponent, full.length, residues.1, residues.2⟩

/-- `childPrefixFast` in limbs; `low` is the child's value. -/
def LimbTables.childPrefix (limbs : LimbTables) (parent : Option LPrefix) (depth digit : Nat) (low : L10) :
    Option LPrefix :=
  let fixed := depth + 1
  let high := L10.add decimalBase low (limbs.width fixed)
  match limbs.commonExponent low high (limbs.tables.shape.bits / 3 + 4) (limbs.tables.widthDigitCount fixed) with
  | none => none
  | some exponent =>
    match parent with
    | none => some (limbs.fullPrefix exponent low)
    | some above =>
      if exponent ≤ above.exponent then
        let extra := above.exponent - exponent
        let residues := limbs.extend low above.length
          (L10.add binaryBase above.residue2 (limbs.negStep2 depth digit))
          (L10.add quinaryBase above.residue5 (limbs.negStep5 depth digit)) exponent extra
        some ⟨exponent, above.length + extra, residues.1, residues.2⟩
      else some (limbs.fullPrefix exponent low)

/-- Rule 1: `R ≢ V (mod 2^m)`. -/
def LimbTables.rule1Prunes (limbs : LimbTables) (info : LPrefix) (fixed : Nat) : Bool :=
  let compared := min info.length (4 * fixed)
  !(info.residue2.truncate (compared / 57) (limbs.power2 (compared % 57))).isZero

/-! ## The search -/

def LimbTables.childOutcome (limbs : LimbTables) (node : LNode) (isLeaf : Bool)
    (base : Option (LCert × L10 × List (LWindow × L10))) (digit : Nat) : LOutcome :=
  let fixed := node.depth + 1
  if isLeaf then
    let tables := limbs.tables
    let shape := tables.shape
    let value := node.value.toNat decimalBase
    let lowNext := value % tables.power16 node.depth + digit * tables.power16 node.depth
    let topNext := digit + 16 * (value / tables.power16 (shape.hexLength - node.depth))
    let leaf := leafValue shape fixed lowNext topNext
    .leaf (if leafQuickTest leaf && isPalindromeIn 10 leaf && isTriPalindrome leaf then some leaf else none)
  else if rule2Limbs base digit then .pruned
  else
    let low := L10.add decimalBase node.value (limbs.step node.depth digit)
    match limbs.childPrefix node.prefixInfo node.depth digit low with
    | none => .descend ⟨fixed, digit, low, none⟩
    | some info =>
      if limbs.rule1Prunes info fixed then .pruned
      else .descend ⟨fixed, digit, low, some info⟩

mutual

/-- `visitFast` on limbs. The children are looped over by `visitDigits` (no closure over the shared tables). -/
def LimbTables.visit (limbs : LimbTables) : Nat → LNode → Count
  | 0, _ => Count.empty
  | remaining + 1, node => limbs.visitDigits remaining node (limbs.rule2Base node) 0 16
termination_by remaining _ => (remaining, 0)

/-- The viable digits `digit .. digit + fuel - 1` of `node`, in order. -/
def LimbTables.visitDigits (limbs : LimbTables) (remaining : Nat) (node : LNode)
    (base : Option (LCert × L10 × List (LWindow × L10))) (digit : Nat) : Nat → Count
  | 0 => Count.empty
  | fuel + 1 =>
    if limbs.isViable node.depth node.previous digit then
      let first : Count :=
        match limbs.childOutcome node (remaining == 0) base digit with
        | .descend child =>
          let result := limbs.visit remaining child
          ⟨result.hits, result.nodes + 1, result.prunes⟩
        | .leaf (some value) => ⟨[value], 1, 0⟩
        | .leaf none => ⟨[], 1, 1⟩
        | .pruned => ⟨[], 1, 1⟩
        | .skip => Count.empty
      first.append (limbs.visitDigits remaining node base (digit + 1) fuel)
    else limbs.visitDigits remaining node base (digit + 1) fuel
termination_by fuel => (remaining, fuel + 1)

end

/-- The subtree below `node`: in limbs when `ok` and the node is well formed, else `visitFast`. -/
def LimbTables.visitEntry (limbs : LimbTables) (remaining : Nat) (node : Node) : Count :=
  if limbs.ok && decide (node.low < limbs.tables.power16 node.depth) &&
      decide (node.top < limbs.tables.power16 node.depth) then
    limbs.visit remaining (limbs.enter node)
  else limbs.tables.visitFast remaining node

/-- Every subtree below depth `split` as its own task, each run by `visitEntry`. -/
def LimbTables.visitParallel (limbs : LimbTables) (split : Nat) : Nat → Node → Task Count
  | 0, _ => .pure Count.empty
  | remaining + 1, node =>
    if split ≤ node.depth then Task.spawn fun _ => limbs.visitEntry (remaining + 1) node
    else
      let tables := limbs.tables
      let value := tables.nodeValue node
      let base := tables.rule2Base node value
      (gatherTasks ((tables.candidates node.depth node.previous).map fun digit =>
        (tables.childOutcomeFast node (remaining == 0) value base digit).task
          (limbs.visitParallel split remaining))).map Count.sum

/-- Search one bit length with tasks below depth `split`. -/
def searchParallel (plan : List PlanLevel) (split bits : Nat) : Count :=
  let limbs := LimbTables.build (Tables.build bits plan)
  (limbs.visitParallel split limbs.tables.shape.depthMax Node.root).get

/-- No hits at any bit length in `[first, first + count)`, with plans `plans bits`. -/
def noHitsWithPlans (plans : Nat → List PlanLevel) (split first count : Nat) : Bool :=
  (List.range' first count).all fun bits => (searchParallel (plans bits) split bits).hits.isEmpty

/-- Chunk of one bit length: the subtrees of the depth-`depth` frontier nodes with index in `[start, stop)`, or
`[start, end)` when `last`, run as tasks (split at depth `split`), report no hits. -/
def chunkClear (plan : List PlanLevel) (split bits depth start stop : Nat) (last : Bool) : Bool :=
  let limbs := LimbTables.build (Tables.build bits plan)
  let tables := limbs.tables
  decide (depth < tables.shape.depthMax) &&
    let nodes := tables.frontier depth Node.root
    let slice := if last then nodes.drop start else (nodes.drop start).take (stop - start)
    let remaining := tables.shape.depthMax - depth
    (gatherTasks (slice.map fun node => limbs.visitParallel split remaining node)).get.all
      fun count => count.hits.isEmpty

end TriPal
