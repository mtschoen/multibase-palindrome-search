import TriPalChecker.Tree

/-!
# Fast pruned search with Rule 2 (checker version 2)

Same tree as `TriPalChecker.Tree` (version 1), with three changes for speed and one new rule:

* powers of 16 and 10 and the middle widths come from per-bit-length tables;
* the reversed decimal prefix `R = rev_p(lo)` is carried from parent to child and extended by the child's new
  prefix digits only (`revLoop` on a small number), instead of rebuilding a digit list per node;
* `visitParallel` runs the subtrees below a split depth as `Task`s (`TriPalProofs.SearchSound` proves its result
  equal to the serial `visit`);
* Rule 2 (docs/VERIFICATION.md, the dual-lattice 5^K window test). A plan supplies, per node depth, an exponent
  `K` and multipliers `lambda`. The checker ignores everything else in the plan: it builds the orbit masks of the
  deeper levels itself and computes each window's shift (`negabs`) and bound (`span`) from them. A wrong plan can
  only lose pruning.

The checker is untrusted: `TriPalProofs.SearchSound` proves that every tri-palindrome is in `hits`.
-/

namespace TriPal

/-! ## Plans and windows -/

/-- One plan level: windows for the children of depth-`depth` nodes, modulus `5^exponent`. -/
structure PlanLevel where
  depth : Nat
  exponent : Nat
  lambdas : List Nat
  deriving Repr

/-- Per window and child digit: `term = lambda * (digit * pairWeight mod Q) mod Q`, `high = bound + term`,
`wraps = (high < Q)`, `low = high - Q`. With these the window test of a child is two comparisons (milestone 4). -/
structure WindowDigit where
  term : Nat
  high : Nat
  wraps : Bool
  low : Nat

/-- A window with its recomputed shift and bound. -/
structure Window where
  lambda : Nat
  shift : Nat
  bound : Nat
  digitTable : Array WindowDigit

/-- The windows of one level, ready to use. -/
structure LevelCert where
  modulus : Nat
  exponent : Nat
  windows : List Window
  /-- `digit * pairWeight depth mod modulus` for `digit < 16` (used by the fast child step). -/
  digitTerms : Array Nat

/-- The orbit classes inside one hex digit: bit positions `t` and `3 - padding - t` (`t <= 3 - padding`) always
agree in a binary and hex palindrome, and higher positions are zero. -/
def classMasks (padding : Nat) : List Nat :=
  (List.range (4 - padding)).filterMap fun position =>
    let mirror := 3 - padding - position
    if position < mirror then some (2 ^ position + 2 ^ mirror)
    else if position == mirror then some (2 ^ position)
    else none

/-- `16^j + 16^(hexLength-1-j)`, or `16^j` for the middle digit. -/
def pairWeight (shape : Shape) (level : Nat) : Nat :=
  if 2 * level + 1 == shape.hexLength then 16 ^ level else 16 ^ level + 16 ^ (shape.hexLength - 1 - level)

/-- The orbit masks of one level. -/
def levelMasks (shape : Shape) (level : Nat) : List Nat :=
  (classMasks shape.padding).map (· * pairWeight shape level)

/-- The orbit masks of `count` levels from `start`. -/
def masksFrom (shape : Shape) (start : Nat) : Nat → List Nat
  | 0 => []
  | count + 1 => levelMasks shape start ++ masksFrom shape (start + 1) count

/-- The orbit masks of every level `>= start`. -/
def deeperMasks (shape : Shape) (start : Nat) : List Nat :=
  masksFrom shape start (shape.depthMax - start)

/-- `(shift, bound)` of a window: each mask's residue `lambda * mask mod Q`, centred into `(-Q/2, Q/2]`; the shift
sums the negative ones' magnitudes and the bound sums all magnitudes (`negabs` and `span` of the plan format). -/
def windowStats (modulus lambda : Nat) : List Nat → Nat × Nat
  | [] => (0, 0)
  | mask :: rest =>
    let residue := lambda * mask % modulus
    let stats := windowStats modulus lambda rest
    if 2 * residue ≤ modulus then (stats.1, stats.2 + residue)
    else (stats.1 + (modulus - residue), stats.2 + (modulus - residue))

def buildCert (shape : Shape) (level : PlanLevel) : LevelCert :=
  let modulus := 5 ^ level.exponent
  let masks := deeperMasks shape (level.depth + 1)
  ⟨modulus, level.exponent, level.lambdas.map (fun lambda =>
    let stats := windowStats modulus lambda masks
    ⟨lambda, stats.1, stats.2, ((List.range 16).map fun digit =>
      let term := lambda * (digit * pairWeight shape level.depth % modulus) % modulus
      let high := stats.2 + term
      ⟨term, high, decide (high < modulus), high - modulus⟩).toArray⟩),
    ((List.range 16).map fun digit => digit * pairWeight shape level.depth % modulus).toArray⟩

/-- Decimal digit count of `value`, in at most `fuel` steps. -/
def countDigits : Nat → Nat → Nat
  | 0, _ => 0
  | fuel + 1, value => if value == 0 then 0 else countDigits fuel (value / 10) + 1

/-! ## Tables -/

/-- `[f 0, ..., f (count-1)]` as an array; read with `getD i (f i)`, which is `f i` whatever `count` is. -/
def tableOf (f : Nat → Nat) (count : Nat) : Array Nat :=
  ((List.range count).map f).toArray

/-- The digits a child at `depth` may take after digit `previous`: the viability filter of version 1. -/
def viableDigits (shape : Shape) (depth previous : Nat) : List Nat :=
  (List.range 16).filter fun digit => childViable shape depth digit previous

structure Tables where
  shape : Shape
  viable : Array (Array (List Nat))
  powers16 : Array Nat
  powers10 : Array Nat
  powers2 : Array Nat
  widths : Array Nat
  widthDigits : Array Nat
  pairWeights : Array Nat
  certs : List (Nat × LevelCert)

def Tables.build (bits : Nat) (plan : List PlanLevel) : Tables :=
  let shape := Shape.ofBits bits
  ⟨shape,
    ((List.range shape.depthMax).map fun depth =>
      ((List.range 16).map fun previous => viableDigits shape depth previous).toArray).toArray,
    tableOf (16 ^ ·) (shape.hexLength + 1), tableOf (10 ^ ·) (bits / 3 + 4), tableOf (2 ^ ·) (bits + 4),
    tableOf (middleWidth shape) (shape.depthMax + 1),
    tableOf (fun fixed => countDigits (bits + 1) (middleWidth shape fixed)) (shape.depthMax + 1),
    tableOf (pairWeight shape) (shape.depthMax + 1), plan.map fun level => (level.depth, buildCert shape level)⟩

/-- `viableDigits`, read from the table. -/
@[inline] def Tables.candidates (tables : Tables) (depth previous : Nat) : List Nat :=
  match tables.viable[depth]? with
  | some row => row.getD previous (viableDigits tables.shape depth previous)
  | none => viableDigits tables.shape depth previous

@[inline] def Tables.power16 (tables : Tables) (exponent : Nat) : Nat := tables.powers16.getD exponent (16 ^ exponent)
@[inline] def Tables.power10 (tables : Tables) (exponent : Nat) : Nat := tables.powers10.getD exponent (10 ^ exponent)
@[inline] def Tables.power2 (tables : Tables) (exponent : Nat) : Nat := tables.powers2.getD exponent (2 ^ exponent)
/-- A start for the exponent search: the decimal digit count of the width (any start is sound). -/
@[inline] def Tables.widthDigitCount (tables : Tables) (fixed : Nat) : Nat := tables.widthDigits.getD fixed 0
@[inline] def Tables.pairWeightAt (tables : Tables) (depth : Nat) : Nat :=
  tables.pairWeights.getD depth (pairWeight tables.shape depth)
@[inline] def Tables.width (tables : Tables) (fixed : Nat) : Nat :=
  tables.widths.getD fixed (middleWidth tables.shape fixed)

/-! ## Decimal prefix -/

/-- Reverse the low `count` decimal digits of `value` onto `accumulator` (digit 0 of `value` comes out on top). -/
def revLoop : Nat → Nat → Nat → Nat
  | _, 0, accumulator => accumulator
  | value, count + 1, accumulator => revLoop (value / 10) count (accumulator * 10 + value % 10)

/-- A node interval's shared decimal prefix: `lo / 10^exponent = quotient > 0` for every `lo` of the interval,
`length` digits, and `reversed = rev(quotient)`. -/
structure Prefix where
  exponent : Nat
  quotient : Nat
  length : Nat
  reversed : Nat

/-- First `e >= exponent` (within `fuel` tries) with `low / 10^e = high / 10^e > 0`. -/
def Tables.commonExponent (tables : Tables) (low high : Nat) : Nat → Nat → Option Nat
  | 0, _ => none
  | fuel + 1, exponent =>
    let power := tables.power10 exponent
    let quotient := low / power
    if quotient == high / power then
      (if quotient == 0 then none else some exponent)
    else tables.commonExponent low high fuel (exponent + 1)

/-- The prefix of the child interval `[low, low + width]`. When the parent's prefix covers this one, only the new
digits are reversed: `rev(q) = rev(q') + 10^p' * rev_j(q mod 10^j)` for `q / 10^j = q'`. -/
def Tables.childPrefix (tables : Tables) (parent : Option Prefix) (fixed low : Nat) : Option Prefix :=
  let width := tables.width fixed
  let high := low + width
  match tables.commonExponent low high (tables.shape.bits / 3 + 4) (tables.widthDigitCount fixed) with
  | none => none
  | some exponent =>
    let quotient := low / tables.power10 exponent
    let full : Prefix :=
      let length := countDigits (Nat.log2 quotient + 1) quotient
      ⟨exponent, quotient, length, revLoop quotient length 0⟩
    match parent with
    | none => some full
    | some above =>
      if exponent ≤ above.exponent then
        let extra := above.exponent - exponent
        some ⟨exponent, quotient, above.length + extra,
          above.reversed + tables.power10 above.length * revLoop (quotient % tables.power10 extra) extra 0⟩
      else some full

/-! ## One child -/

/-- A node: `depth` digits fixed at each end. -/
structure Node where
  depth : Nat
  low : Nat
  top : Nat
  previous : Nat
  prefixInfo : Option Prefix

def Node.root : Node := ⟨0, 0, 0, 0, none⟩

/-- Rule 1 on a child with prefix `info`. -/
def Tables.rule1Prunes (tables : Tables) (info : Prefix) (fixed lowNext : Nat) : Bool :=
  let modulus := tables.power2 (min info.length (4 * fixed))
  info.reversed % modulus != lowNext % modulus

/-- Rule 2 on a child with value `low` (all fixed digits), using the node's prefix. -/
def Tables.rule2Prunes (tables : Tables) (node : Node) (low : Nat) : Bool :=
  match node.prefixInfo, tables.certs.find? (fun entry => entry.1 == node.depth) with
  | some info, some (_, cert) =>
    decide (cert.exponent ≤ info.length) &&
      let modulus := cert.modulus
      let target := (info.reversed % modulus + modulus - low % modulus) % modulus
      cert.windows.any fun window => decide (window.bound < (window.lambda * target + window.shift) % modulus)
  | _, _ => false

inductive Outcome where
  | skip
  | leaf (hit : Option Nat)
  | pruned
  | descend (child : Node)

/-- A viable child (`digit` from `candidates`). -/
def Tables.childOutcome (tables : Tables) (node : Node) (isLeaf : Bool) (digit : Nat) : Outcome :=
  let shape := tables.shape
  let fixed := node.depth + 1
  let lowNext := node.low + digit * tables.power16 node.depth
  let topNext := digit + 16 * node.top
  if isLeaf then
    let value := leafValue shape fixed lowNext topNext
    .leaf (if leafQuickTest value && isPalindromeIn 10 value && isTriPalindrome value then some value else none)
  else
    let low := topNext * tables.power16 (shape.hexLength - fixed) + lowNext
    if tables.rule2Prunes node low then .pruned
    else
      match tables.childPrefix node.prefixInfo fixed low with
      | none => .descend ⟨fixed, lowNext, topNext, digit, none⟩
      | some info =>
        if tables.rule1Prunes info fixed lowNext then .pruned
        else .descend ⟨fixed, lowNext, topNext, digit, some info⟩

/-! ## The search -/

/-- Surviving leaves, examined nodes, and prunes (Rule 1, Rule 2 and failed leaves, the C code's `prunes`). -/
structure Count where
  hits : List Nat
  nodes : Nat
  prunes : Nat
  deriving Repr

def Count.empty : Count := ⟨[], 0, 0⟩

def Count.append (first second : Count) : Count :=
  ⟨first.hits ++ second.hits, first.nodes + second.nodes, first.prunes + second.prunes⟩

def Count.sum : List Count → Count
  | [] => Count.empty
  | count :: rest => count.append (Count.sum rest)

def Outcome.count (outcome : Outcome) (below : Node → Count) : Count :=
  match outcome with
  | .skip => Count.empty
  | .leaf (some value) => ⟨[value], 1, 0⟩
  | .leaf none => ⟨[], 1, 1⟩
  | .pruned => ⟨[], 1, 1⟩
  | .descend child =>
    let result := below child
    ⟨result.hits, result.nodes + 1, result.prunes⟩

/-- Search below `node` with `remaining` levels left. -/
def Tables.visit (tables : Tables) : Nat → Node → Count
  | 0, _ => Count.empty
  | remaining + 1, node =>
    Count.sum ((tables.candidates node.depth node.previous).map fun digit =>
      (tables.childOutcome node (remaining == 0) digit).count (tables.visit remaining))

/-! ## Fast child step (milestone 3)

The same outcomes as `childOutcome` (`TriPalProofs.FastEquality` proves `visitFast = visit`) with fewer big-number
operations per child: the node's own value and its Rule 2 base `(R - nodeLow) mod Q` are computed once per node;
a child's Rule 2 target is `(base - digit * pairWeight) mod Q` with the second term read from a table, so a child
discarded by Rule 2 never builds its 500-bit value; the child value is `nodeLow + digit * pairWeight`; and the
exponent search returns the quotient it already computed. -/

/-- `commonExponent` that also returns `low / 10^e`. -/
def Tables.commonExponentQuotient (tables : Tables) (low high : Nat) : Nat → Nat → Option (Nat × Nat)
  | 0, _ => none
  | fuel + 1, exponent =>
    let power := tables.power10 exponent
    let quotient := low / power
    if quotient == high / power then
      (if quotient == 0 then none else some (exponent, quotient))
    else tables.commonExponentQuotient low high fuel (exponent + 1)

/-- A prefix rebuilt from scratch: digit count and full reversal of the quotient. -/
def fullPrefix (exponent quotient : Nat) : Prefix :=
  let length := countDigits (Nat.log2 quotient + 1) quotient
  ⟨exponent, quotient, length, revLoop quotient length 0⟩

/-- `childPrefix` with the quotient reused and the full rebuild computed only in the branches that use it (a
`let` before the `match` is evaluated eagerly by the compiled code). -/
def Tables.childPrefixFast (tables : Tables) (parent : Option Prefix) (fixed low : Nat) : Option Prefix :=
  let width := tables.width fixed
  let high := low + width
  match tables.commonExponentQuotient low high (tables.shape.bits / 3 + 4) (tables.widthDigitCount fixed) with
  | none => none
  | some (exponent, quotient) =>
    match parent with
    | none => some (fullPrefix exponent quotient)
    | some above =>
      if exponent ≤ above.exponent then
        let extra := above.exponent - exponent
        some ⟨exponent, quotient, above.length + extra,
          above.reversed + tables.power10 above.length * revLoop (quotient % tables.power10 extra) extra 0⟩
      else some (fullPrefix exponent quotient)

/-- The node's value (all fixed digits). -/
@[inline] def Tables.nodeValue (tables : Tables) (node : Node) : Nat :=
  node.top * tables.power16 (tables.shape.hexLength - node.depth) + node.low

/-- How many windows get a per-node precomputed value (most children are decided by the first two or three). -/
def fastWindowCount : Nat := 4

/-- Rule 2 data shared by the children of `node`: the level, `start = (R - nodeValue) mod Q`, and for the first
`fastWindowCount` windows `(lambda * start + shift) mod Q`. -/
def Tables.rule2Base (tables : Tables) (node : Node) (value : Nat) : Option (LevelCert × Nat × List Nat) :=
  match node.prefixInfo, tables.certs.find? (fun entry => entry.1 == node.depth) with
  | some info, some (_, cert) =>
    if cert.exponent ≤ info.length then
      let start := (info.reversed % cert.modulus + cert.modulus - value % cert.modulus) % cert.modulus
      some (cert, start, (cert.windows.take fastWindowCount).map fun window =>
        (window.lambda * start + window.shift) % cert.modulus)
    else none
  | _, _ => none

/-- The window test from the precomputed node value `fixedPart` and the digit's table entry: no big-number
arithmetic, only comparisons. -/
@[inline] def windowFiresFast (fixedPart : Nat) (entry : WindowDigit) : Bool :=
  if entry.term ≤ fixedPart then decide (entry.high < fixedPart) else (entry.wraps || decide (entry.low < fixedPart))

def rule2Fast (base : Option (LevelCert × Nat × List Nat)) (digit : Nat) : Bool :=
  match base with
  | none => false
  | some (cert, start, fixedParts) =>
    ((cert.windows.take fastWindowCount).zip fixedParts).any (fun (window, fixedPart) =>
        windowFiresFast fixedPart (window.digitTable.getD digit ⟨0, 0, false, 0⟩)) ||
      (cert.windows.drop fastWindowCount).any fun window =>
        let modulus := cert.modulus
        let target := (start + modulus - cert.digitTerms.getD digit 0) % modulus
        decide (window.bound < (window.lambda * target + window.shift) % modulus)

def Tables.childOutcomeFast (tables : Tables) (node : Node) (isLeaf : Bool) (value : Nat)
    (base : Option (LevelCert × Nat × List Nat)) (digit : Nat) : Outcome :=
  let shape := tables.shape
  let fixed := node.depth + 1
  if isLeaf then
    let lowNext := node.low + digit * tables.power16 node.depth
    let topNext := digit + 16 * node.top
    let leaf := leafValue shape fixed lowNext topNext
    .leaf (if leafQuickTest leaf && isPalindromeIn 10 leaf && isTriPalindrome leaf then some leaf else none)
  else if rule2Fast base digit then .pruned
  else
    let lowNext := node.low + digit * tables.power16 node.depth
    let topNext := digit + 16 * node.top
    let low := value + digit * tables.pairWeightAt node.depth
    match tables.childPrefixFast node.prefixInfo fixed low with
    | none => .descend ⟨fixed, lowNext, topNext, digit, none⟩
    | some info =>
      if tables.rule1Prunes info fixed lowNext then .pruned
      else .descend ⟨fixed, lowNext, topNext, digit, some info⟩

/-- `visit` with the fast child step. -/
def Tables.visitFast (tables : Tables) : Nat → Node → Count
  | 0, _ => Count.empty
  | remaining + 1, node =>
    let value := tables.nodeValue node
    let base := tables.rule2Base node value
    Count.sum ((tables.candidates node.depth node.previous).map fun digit =>
      (tables.childOutcomeFast node (remaining == 0) value base digit).count (tables.visitFast remaining))

def Outcome.task (outcome : Outcome) (below : Node → Task Count) : Task Count :=
  match outcome with
  | .descend child => (below child).map fun result => ⟨result.hits, result.nodes + 1, result.prunes⟩
  | other => .pure (other.count fun _ => Count.empty)

/-- A task for the list of results of `tasks` (they are already running). -/
def gatherTasks : List (Task Count) → Task (List Count)
  | [] => .pure []
  | task :: rest => task.bind fun first => (gatherTasks rest).map fun others => first :: others

/-- `visitFast` with every subtree below depth `split` run as its own task. -/
def Tables.visitParallel (tables : Tables) (split : Nat) : Nat → Node → Task Count
  | 0, _ => .pure Count.empty
  | remaining + 1, node =>
    if split ≤ node.depth then Task.spawn fun _ => tables.visitFast (remaining + 1) node
    else
      let value := tables.nodeValue node
      let base := tables.rule2Base node value
      (gatherTasks ((tables.candidates node.depth node.previous).map fun digit =>
        (tables.childOutcomeFast node (remaining == 0) value base digit).task
          (tables.visitParallel split remaining))).map Count.sum

/-- Search one bit length serially. -/
def search (plan : List PlanLevel) (bits : Nat) : Count :=
  let tables := Tables.build bits plan
  tables.visit tables.shape.depthMax Node.root

/-- Search one bit length serially with the fast child step. -/
def searchFast (plan : List PlanLevel) (bits : Nat) : Count :=
  let tables := Tables.build bits plan
  tables.visitFast tables.shape.depthMax Node.root

/-- Search one bit length with tasks below depth `split`. -/
def searchParallel (plan : List PlanLevel) (split bits : Nat) : Count :=
  let tables := Tables.build bits plan
  (tables.visitParallel split tables.shape.depthMax Node.root).get

/-- No hits at any bit length in `[first, first + count)`, with plans `plans bits`. -/
def noHitsWithPlans (plans : Nat → List PlanLevel) (split first count : Nat) : Bool :=
  (List.range' first count).all fun bits => (searchParallel (plans bits) split bits).hits.isEmpty

end TriPal

/-! ## Frontier chunks -/

namespace TriPal

/-- The examined nodes `levels` levels below `node` (non-leaf expansion only), in search order. -/
def Tables.frontier (tables : Tables) : Nat → Node → List Node
  | 0, node => [node]
  | levels + 1, node =>
    (tables.candidates node.depth node.previous).flatMap fun digit =>
      match tables.childOutcome node false digit with
      | .descend child => tables.frontier levels child
      | _ => []

/-- Chunk of one bit length: the subtrees of the depth-`depth` frontier nodes with index in `[start, stop)`, or
`[start, end)` when `last`, run as tasks (split at depth `split`), report no hits. -/
def chunkClear (plan : List PlanLevel) (split bits depth start stop : Nat) (last : Bool) : Bool :=
  let tables := Tables.build bits plan
  decide (depth < tables.shape.depthMax) &&
    let nodes := tables.frontier depth Node.root
    let slice := if last then nodes.drop start else (nodes.drop start).take (stop - start)
    let remaining := tables.shape.depthMax - depth
    (gatherTasks (slice.map fun node => tables.visitParallel split remaining node)).get.all
      fun count => count.hits.isEmpty

end TriPal
