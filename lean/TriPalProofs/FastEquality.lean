import TriPalProofs.SearchFacts

/-!
# The fast child step equals the milestone 2 child step

`Tables.visitFast_eq`: on every node whose depth leaves room for the remaining levels, `visitFast` returns exactly
the `Count` of `visit` (same hits, nodes and prunes). The parts:

* `commonExponentQuotient` is `commonExponent` paired with the quotient, so `childPrefixFast = childPrefix`;
* the child value `nodeValue + digit * pairWeight` equals `topNext * 16^(L - fixed) + lowNext` (`childValue_eq`);
* the Rule 2 target `(base - digitTerm) mod Q` equals `(R - childValue) mod Q` (`target_shift`).
-/

namespace TriPal

@[simp] theorem Tables.pairWeightAt_eq (bits : ℕ) (plan : List PlanLevel) (depth : ℕ) :
    (Tables.build bits plan).pairWeightAt depth = pairWeight (Shape.ofBits bits) depth := tableOf_getD _ _ _

theorem Tables.commonExponentQuotient_eq (tables : Tables) (low high : ℕ) : ∀ fuel exponent,
    tables.commonExponentQuotient low high fuel exponent =
      (tables.commonExponent low high fuel exponent).map fun result => (result, low / tables.power10 result)
  | 0, _ => rfl
  | fuel + 1, exponent => by
    simp only [Tables.commonExponentQuotient, Tables.commonExponent]
    split_ifs <;> simp [Tables.commonExponentQuotient_eq tables low high fuel (exponent + 1)]

theorem Tables.childPrefixFast_eq (tables : Tables) (parent : Option Prefix) (fixed low : ℕ) :
    tables.childPrefixFast parent fixed low = tables.childPrefix parent fixed low := by
  unfold Tables.childPrefixFast Tables.childPrefix
  dsimp only
  rw [Tables.commonExponentQuotient_eq]
  cases tables.commonExponent low (low + tables.width fixed) (tables.shape.bits / 3 + 4)
    (tables.widthDigitCount fixed) <;> rfl

/-- `(low + (R - low) mod Q) mod Q = R mod Q`. -/
theorem forward_target {modulus : ℕ} (hmodulus : 0 < modulus) (low reversed : ℕ) :
    (low + (reversed % modulus + modulus - low % modulus) % modulus) % modulus = reversed % modulus := by
  have h1 := Nat.mod_lt low hmodulus
  rw [Nat.add_mod, Nat.mod_mod, Nat.add_mod_mod,
    show low % modulus + (reversed % modulus + modulus - low % modulus) = reversed % modulus + modulus by omega,
    Nat.add_mod_right, Nat.mod_mod]

theorem target_shift {modulus : ℕ} (hmodulus : 0 < modulus) (reversed value term : ℕ) :
    ((reversed % modulus + modulus - value % modulus) % modulus + modulus - term % modulus) % modulus =
      (reversed % modulus + modulus - (value + term) % modulus) % modulus := by
  set start := (reversed % modulus + modulus - value % modulus) % modulus with hstart
  have hstartLt : start < modulus := Nat.mod_lt _ hmodulus
  set x := (start + modulus - term % modulus) % modulus with hx
  have hxLt : x < modulus := Nat.mod_lt _ hmodulus
  have hterm : (term + x) % modulus = start := by
    have := forward_target hmodulus term start
    rwa [Nat.mod_eq_of_lt hstartLt] at this
  have hall : (value + term + x) % modulus = reversed % modulus := by
    have h1 : (value + term + x) % modulus = (value + (term + x) % modulus) % modulus := by
      rw [Nat.add_assoc]
      exact (Nat.add_mod_mod value (term + x) modulus).symm
    rw [h1, hterm, hstart]
    exact forward_target hmodulus value reversed
  have := target_eq hmodulus hall
  rwa [Nat.mod_eq_of_lt hxLt] at this

/-- The child value from the node value. -/
theorem childValue_eq (shape : Shape) (node : Node) (digit : ℕ)
    (h : 2 * node.depth + 1 < shape.hexLength) :
    node.top * 16 ^ (shape.hexLength - node.depth) + node.low + digit * pairWeight shape node.depth =
      (digit + 16 * node.top) * 16 ^ (shape.hexLength - (node.depth + 1)) + (node.low + digit * 16 ^ node.depth) := by
  have hne : (2 * node.depth + 1 == shape.hexLength) = false := by simp; omega
  unfold pairWeight
  rw [hne]
  simp only [Bool.false_eq_true, ite_false]
  rw [show shape.hexLength - node.depth = (shape.hexLength - (node.depth + 1)) + 1 by omega,
    show shape.hexLength - 1 - node.depth = shape.hexLength - (node.depth + 1) by omega, pow_succ]
  ring

theorem rule2Fast_eq (bits : ℕ) (plan : List PlanLevel) (node : Node) (digit : ℕ) (hdigit : digit < 16)
    (value : ℕ) :
    rule2Fast ((Tables.build bits plan).rule2Base node value) digit =
      (Tables.build bits plan).rule2Prunes node (value + digit * pairWeight (Shape.ofBits bits) node.depth) := by
  unfold Tables.rule2Base Tables.rule2Prunes
  split
  · rename_i info entry cert hinfo hfind
    have hkey := List.find?_some hfind
    have hmem := List.mem_of_find?_eq_some hfind
    simp only [Tables.build, List.mem_map] at hmem
    obtain ⟨level, _, hlevel⟩ := hmem
    simp only [Prod.mk.injEq] at hlevel
    obtain ⟨hdepth, rfl⟩ := hlevel
    simp only [beq_iff_eq] at hkey
    split_ifs with hK
    · simp only [rule2Fast, hK, decide_true, Bool.true_and]
      have hterm : (buildCert (Shape.ofBits bits) level).digitTerms.getD digit 0 =
          digit * pairWeight (Shape.ofBits bits) node.depth % (buildCert (Shape.ofBits bits) level).modulus := by
        simp [buildCert, Array.getD, hdigit, hdepth, hkey]
      rw [hterm, target_shift (by simp [buildCert])]
    · simp [rule2Fast, hK]
  · rfl

theorem childOutcomeFast_eq (bits : ℕ) (plan : List PlanLevel) (node : Node) (isLeaf : Bool) (digit : ℕ)
    (hdigit : digit < 16) (hinner : isLeaf = false → 2 * node.depth + 3 ≤ (Shape.ofBits bits).hexLength) :
    (Tables.build bits plan).childOutcomeFast node isLeaf ((Tables.build bits plan).nodeValue node)
        ((Tables.build bits plan).rule2Base node ((Tables.build bits plan).nodeValue node)) digit =
      (Tables.build bits plan).childOutcome node isLeaf digit := by
  cases isLeaf
  · have h := hinner rfl
    unfold Tables.childOutcomeFast Tables.childOutcome
    simp only [Bool.false_eq_true, ite_false, Tables.build_shape, Tables.pairWeightAt_eq, Tables.power16_eq,
      Tables.nodeValue]
    rw [rule2Fast_eq bits plan node digit hdigit, childValue_eq _ node digit (by omega)]
    simp only [Tables.childPrefixFast_eq]
  · rfl

theorem Outcome.count_congr (outcome : Outcome) (first second : Node → Count)
    (h : ∀ child, outcome = .descend child → first child = second child) :
    outcome.count first = outcome.count second := by
  cases outcome with
  | descend child => simp [Outcome.count, h child rfl]
  | leaf hit => cases hit <;> rfl
  | skip => rfl
  | pruned => rfl

theorem Tables.childOutcome_descend_depth (tables : Tables) (node : Node) (isLeaf : Bool) (digit : ℕ)
    (child : Node) (h : tables.childOutcome node isLeaf digit = .descend child) : child.depth = node.depth + 1 := by
  unfold Tables.childOutcome at h
  dsimp only at h
  split at h
  · simp at h
  · split at h
    · simp at h
    · split at h
      · cases h
        rfl
      · split at h
        · simp at h
        · cases h
          rfl

theorem Tables.visitFast_eq (bits : ℕ) (plan : List PlanLevel) : ∀ remaining (node : Node),
    node.depth + remaining ≤ (Shape.ofBits bits).depthMax →
      (Tables.build bits plan).visitFast remaining node = (Tables.build bits plan).visit remaining node
  | 0, _, _ => rfl
  | remaining + 1, node, h => by
    unfold Tables.visitFast Tables.visit
    simp only
    congr 1
    apply List.map_congr_left
    intro digit hdigit
    rw [Tables.candidates_eq, viableDigits, List.mem_filter, List.mem_range] at hdigit
    rw [childOutcomeFast_eq bits plan node _ digit hdigit.1 (by
      intro hleaf
      simp only [Shape.ofBits] at h ⊢
      cases remaining with
      | zero => simp at hleaf
      | succ r => omega)]
    apply Outcome.count_congr
    intro child hchild
    have := (Tables.build bits plan).childOutcome_descend_depth _ _ _ _ hchild
    exact Tables.visitFast_eq bits plan remaining child (by omega)

end TriPal
