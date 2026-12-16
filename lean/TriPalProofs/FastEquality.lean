import Mathlib.Data.ZMod.Basic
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

/-! ## The allocation-free window test (milestone 4) -/

theorem window_residue {modulus : ℕ} (hmodulus : 0 < modulus) (lambda shift start term : ℕ) (hterm : term < modulus) :
    (lambda * ((start + modulus - term) % modulus) + shift) % modulus =
      ((lambda * start + shift) % modulus + modulus - lambda * term % modulus) % modulus := by
  apply (ZMod.natCast_eq_natCast_iff' _ _ modulus).mp
  have h1 : term ≤ start + modulus := by omega
  have h2 : lambda * term % modulus ≤ (lambda * start + shift) % modulus + modulus := by
    have := Nat.mod_lt (lambda * term) hmodulus
    omega
  push_cast [Nat.cast_sub h2, Nat.cast_sub h1, ZMod.natCast_mod, ZMod.natCast_self]
  ring

theorem windowFiresFast_correct {modulus : ℕ} (hmodulus : 0 < modulus) (lambda shift bound start term : ℕ)
    (hterm : term < modulus) :
    windowFiresFast ((lambda * start + shift) % modulus)
        ⟨lambda * term % modulus, bound + lambda * term % modulus,
          decide (bound + lambda * term % modulus < modulus), bound + lambda * term % modulus - modulus⟩ =
      decide (bound < (lambda * ((start + modulus - term) % modulus) + shift) % modulus) := by
  rw [window_residue hmodulus lambda shift start term hterm]
  have ha := Nat.mod_lt (lambda * start + shift) hmodulus
  have hb := Nat.mod_lt (lambda * term) hmodulus
  set a := (lambda * start + shift) % modulus
  set b := lambda * term % modulus
  unfold windowFiresFast
  simp only
  split_ifs with h
  · rw [show a + modulus - b = (a - b) + modulus by omega, Nat.add_mod_right, Nat.mod_eq_of_lt (by omega)]
    apply Bool.eq_iff_iff.mpr
    simp only [decide_eq_true_eq]
    omega
  · rw [Nat.mod_eq_of_lt (by omega)]
    apply Bool.eq_iff_iff.mpr
    simp only [Bool.or_eq_true, decide_eq_true_eq]
    omega

theorem any_congr_mem {α : Type} {list : List α} {first second : α → Bool}
    (h : ∀ x ∈ list, first x = second x) : list.any first = list.any second := by
  induction list with
  | nil => rfl
  | cons head tail ih =>
    simp only [List.any_cons]
    rw [h head (by simp), ih (fun x hx => h x (by simp [hx]))]

theorem zip_map_self {α β : Type} (f : α → β) : ∀ list : List α,
    list.zip (list.map f) = list.map fun x => (x, f x)
  | [] => rfl
  | head :: tail => by simp [zip_map_self f tail]

theorem digitTable_getD {β : Type} (g : ℕ → β) (default : β) {digit : ℕ} (hdigit : digit < 16) :
    (((List.range 16).map g).toArray).getD digit default = g digit := by
  simp [Array.getD_eq_getD_getElem?, hdigit]

/-- The table-driven Rule 2 test equals testing every window on the target. -/
theorem rule2Fast_some (shape : Shape) (level : PlanLevel) (start digit : ℕ) (hdigit : digit < 16) :
    rule2Fast (some (buildCert shape level, start,
        ((buildCert shape level).windows.take fastWindowCount).map fun window =>
          (window.lambda * start + window.shift) % (buildCert shape level).modulus)) digit =
      (buildCert shape level).windows.any fun window =>
        decide (window.bound < (window.lambda *
          ((start + (buildCert shape level).modulus - (buildCert shape level).digitTerms.getD digit 0) %
            (buildCert shape level).modulus) + window.shift) % (buildCert shape level).modulus) := by
  have hmodulus : 0 < (buildCert shape level).modulus := by simp [buildCert]
  have hterm : (buildCert shape level).digitTerms.getD digit 0 =
      digit * pairWeight shape level.depth % (buildCert shape level).modulus := by
    simp [buildCert, Array.getD, hdigit]
  simp only [rule2Fast]
  conv_rhs => rw [← List.take_append_drop fastWindowCount (buildCert shape level).windows]
  rw [List.any_append, zip_map_self, List.any_map]
  congr 1
  apply any_congr_mem
  intro window hwindow
  have hmem := List.mem_of_mem_take hwindow
  simp only [buildCert, List.mem_map] at hmem
  obtain ⟨lambda, _, rfl⟩ := hmem
  simp only [Function.comp_apply]
  rw [hterm, digitTable_getD _ _ hdigit]
  exact windowFiresFast_correct hmodulus _ _ _ _ _ (Nat.mod_lt _ hmodulus)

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
    · dsimp only
      rw [rule2Fast_some _ _ _ _ hdigit]
      simp only [hK, decide_true, Bool.true_and]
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
