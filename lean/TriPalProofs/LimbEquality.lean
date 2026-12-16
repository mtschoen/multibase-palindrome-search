import TriPalProofs.LimbPrefix

/-!
# The limb search equals the milestone 4 search

`LimbTables.visitEntry_eq`: for every node whose depth leaves room for the remaining levels, the limb search returns
exactly the `Count` of `visitFast` (same hits, nodes and prunes). `LimbTables.visitParallel_get` lifts this to the
task-parallel search. The parts:

* a limb node stands for a `Node` (`NodeRel`): same depth and previous digit, the value in decimal limbs, and the
  residues of `reversed - value` (`PrefixRel`);
* the decimal prefix exponent read off limbs equals `commonExponentQuotient`, and the residues follow the reversed
  prefix through `extend` (`childPrefix_rel`);
* Rule 1 on the binary residue equals `rule1Prunes` (`rule1Prunes_eq`), Rule 2 on the quinary residue equals
  `rule2Fast` (`rule2Limbs_eq`).
-/

namespace TriPal

/-! ## Rule 1 -/

set_option exponentiation.threshold 600 in
theorem LimbTables.rule1Prunes_eq (bits : ℕ) (plan : List PlanLevel) {lp : LPrefix} {p : Prefix} {child lowNext : ℕ}
    (hrel : PrefixRel child (some lp) (some p)) {fixed : ℕ} (hfixed : 4 * fixed ≤ 570)
    (hlow : child % 2 ^ (4 * fixed) = lowNext % 2 ^ (4 * fixed)) :
    (LimbTables.build (Tables.build bits plan)).rule1Prunes lp fixed =
      (Tables.build bits plan).rule1Prunes p fixed lowNext := by
  obtain ⟨_, hlength, h2, _, c2, _⟩ := hrel
  unfold LimbTables.rule1Prunes Tables.rule1Prunes
  dsimp only
  rw [LimbTables.power2_eq, Tables.power2_eq, hlength]
  generalize hm : min p.length (4 * fixed) = m
  have hmLe : m ≤ 4 * fixed := hm ▸ min_le_right _ _
  have hsplit : binaryBase ^ (m / 57) * 2 ^ (m % 57) = 2 ^ m := by
    rw [binaryBase_eq, ← pow_mul, ← pow_add, Nat.div_add_mod]
  have hpartial : 2 ^ (m % 57) ∣ binaryBase := by
    rw [binaryBase_eq]; exact Nat.pow_dvd_pow 2 (Nat.mod_lt _ (by norm_num)).le
  rw [L10.isZero_eq binaryBase_pos, L10.toNat_truncate (by positivity) hpartial h2, hsplit]
  have hdvd : 2 ^ m ∣ binaryModulus := by
    have h : 2 ^ m ∣ (2 ^ 57) ^ 10 := by
      rw [← pow_mul]
      exact Nat.pow_dvd_pow 2 (by omega)
    rwa [← binaryBase_eq] at h
  have hcast := congrArg (ZMod.castHom hdvd (ZMod (2 ^ m))) c2
  simp only [map_natCast, map_sub] at hcast
  have hchild : child % 2 ^ m = lowNext % 2 ^ m := by
    have hdvd' : 2 ^ m ∣ 2 ^ (4 * fixed) := Nat.pow_dvd_pow 2 hmLe
    rw [← Nat.mod_mod_of_dvd child hdvd', hlow, Nat.mod_mod_of_dvd _ hdvd']
  have key : lp.residue2.toNat binaryBase % 2 ^ m = 0 ↔ p.reversed % 2 ^ m = lowNext % 2 ^ m := by
    have e1 := ZMod.natCast_eq_natCast_iff' (lp.residue2.toNat binaryBase) 0 (2 ^ m)
    rw [Nat.cast_zero, hcast, sub_eq_zero, ZMod.natCast_eq_natCast_iff', Nat.zero_mod] at e1
    rw [← hchild]
    exact e1.symm
  by_cases h : p.reversed % 2 ^ m = lowNext % 2 ^ m
  · simp [key.mpr h, h]
  · simp [mt key.mp h, h]

/-! ## Nodes -/

/-- The limb node `limbNode` stands for `node`: same depth and previous digit, the node value in decimal limbs,
and the prefix residues. Also records the digit bounds of the low and high parts. -/
structure NodeRel (shape : Shape) (limbNode : LNode) (node : Node) : Prop where
  depth : limbNode.depth = node.depth
  previous : limbNode.previous = node.previous
  low : node.low < 16 ^ node.depth
  top : node.top < 16 ^ node.depth
  normal : limbNode.value.Normal decimalBase
  value : limbNode.value.toNat decimalBase = node.top * 16 ^ (shape.hexLength - node.depth) + node.low
  prefixRel : PrefixRel (node.top * 16 ^ (shape.hexLength - node.depth) + node.low) limbNode.prefixInfo
    node.prefixInfo

inductive OutRel (shape : Shape) : LOutcome → Outcome → Prop
  | skip : OutRel shape .skip .skip
  | pruned : OutRel shape .pruned .pruned
  | leaf (hit : Option ℕ) : OutRel shape (.leaf hit) (.leaf hit)
  | descend {limbChild : LNode} {child : Node} : NodeRel shape limbChild child →
      OutRel shape (.descend limbChild) (.descend child)

theorem lowNext_lt {low depth digit : ℕ} (hlow : low < 16 ^ depth) (hdigit : digit < 16) :
    low + digit * 16 ^ depth < 16 ^ (depth + 1) := by
  have h := Nat.mul_le_mul_right (16 ^ depth) (show digit ≤ 15 by omega)
  rw [pow_succ]
  omega

theorem topNext_lt {top depth digit : ℕ} (htop : top < 16 ^ depth) (hdigit : digit < 16) :
    digit + 16 * top < 16 ^ (depth + 1) := by
  rw [pow_succ]
  omega

theorem value_lt {hexLength depth top low : ℕ} (hlow : low < 16 ^ depth) (htop : top < 16 ^ depth)
    (h : 2 * depth ≤ hexLength) : top * 16 ^ (hexLength - depth) + low < 16 ^ hexLength := by
  have hle : 16 ^ depth ≤ 16 ^ (hexLength - depth) := Nat.pow_le_pow_right (by norm_num) (by omega)
  calc top * 16 ^ (hexLength - depth) + low < top * 16 ^ (hexLength - depth) + 16 ^ (hexLength - depth) := by omega
    _ = (top + 1) * 16 ^ (hexLength - depth) := by ring
    _ ≤ 16 ^ depth * 16 ^ (hexLength - depth) := Nat.mul_le_mul_right _ htop
    _ = 16 ^ hexLength := by rw [← pow_add]; congr 1; omega

theorem sixteen_pow_bound {bits : ℕ} (h : bits ≤ 512) : 2 * 16 ^ (Shape.ofBits bits).hexLength < decimalBase ^ 10 := by
  have : 16 ^ (Shape.ofBits bits).hexLength ≤ 16 ^ 128 :=
    Nat.pow_le_pow_right (by norm_num) (by simp only [Shape.ofBits]; omega)
  have hbig : 2 * 16 ^ 128 < decimalBase ^ 10 := by norm_num [decimalBase]
  omega

theorem child_mod (shape : Shape) {fixed lowNext topNext : ℕ} (h : 2 * fixed ≤ shape.hexLength) :
    (topNext * 16 ^ (shape.hexLength - fixed) + lowNext) % 2 ^ (4 * fixed) = lowNext % 2 ^ (4 * fixed) := by
  have hdvd : 2 ^ (4 * fixed) ∣ 16 ^ (shape.hexLength - fixed) := by
    rw [show (16 : ℕ) = 2 ^ 4 by norm_num, ← pow_mul]
    exact Nat.pow_dvd_pow 2 (by omega)
  obtain ⟨c, hc⟩ := hdvd
  rw [hc, show topNext * (2 ^ (4 * fixed) * c) + lowNext = lowNext + 2 ^ (4 * fixed) * (topNext * c) by ring,
    Nat.add_mul_mod_self_left]

theorem LimbTables.childOutcome_rel {bits : ℕ} {plan : List PlanLevel}
    (hok : (LimbTables.build (Tables.build bits plan)).ok = true) {limbNode : LNode} {node : Node}
    (hrel : NodeRel (Shape.ofBits bits) limbNode node) {digit : ℕ} (hdigit : digit < 16) (isLeaf : Bool)
    (hdepth : 2 * node.depth + 1 ≤ (Shape.ofBits bits).hexLength)
    (hinner : isLeaf = false → 2 * node.depth + 3 ≤ (Shape.ofBits bits).hexLength) :
    OutRel (Shape.ofBits bits)
      ((LimbTables.build (Tables.build bits plan)).childOutcome limbNode isLeaf
        ((LimbTables.build (Tables.build bits plan)).rule2Base limbNode) digit)
      ((Tables.build bits plan).childOutcomeFast node isLeaf ((Tables.build bits plan).nodeValue node)
        ((Tables.build bits plan).rule2Base node ((Tables.build bits plan).nodeValue node)) digit) := by
  have hbits : bits ≤ 512 := (LimbTables.ok_spec hok).1
  have hV : (Tables.build bits plan).nodeValue node =
      node.top * 16 ^ ((Shape.ofBits bits).hexLength - node.depth) + node.low := by
    simp [Tables.nodeValue]
  have hVlt := value_lt hrel.low hrel.top (show 2 * node.depth ≤ (Shape.ofBits bits).hexLength by omega)
  have hsixteen := sixteen_pow_bound (bits := bits) hbits
  cases isLeaf
  · have h := hinner rfl
    unfold LimbTables.childOutcome Tables.childOutcomeFast
    simp only [Bool.false_eq_true, ite_false]
    rw [rule2Limbs_eq hok hrel.depth (hV ▸ hrel.prefixRel) hdigit]
    split_ifs with hrule2
    · exact OutRel.pruned
    · rw [LimbTables.step_eq _ _ hdigit, hrel.depth]
      simp only [Tables.build_shape, Tables.pairWeightAt_eq, Tables.power16_eq]
      rw [hV]
      obtain ⟨V, hVdef⟩ : ∃ V, V = node.top * 16 ^ ((Shape.ofBits bits).hexLength - node.depth) + node.low :=
        ⟨_, rfl⟩
      rw [← hVdef] at hVlt ⊢
      have hrelValue : limbNode.value.toNat decimalBase = V := by rw [hrel.value, hVdef]
      have hrelPrefix : PrefixRel V limbNode.prefixInfo node.prefixInfo := hVdef ▸ hrel.prefixRel
      have hchildValue := childValue_eq (Shape.ofBits bits) node digit (by omega)
      rw [← hVdef] at hchildValue
      have hchildLt : V + digit * pairWeight (Shape.ofBits bits) node.depth < 16 ^ (Shape.ofBits bits).hexLength := by
        rw [hchildValue]
        exact value_lt (lowNext_lt hrel.low hdigit) (topNext_lt hrel.top hdigit) (by omega)
      have hstepNormal := L10.normal_ofNat decimalBase_pos (digit * pairWeight (Shape.ofBits bits) node.depth)
      have hlowNormal := L10.normal_add hrel.normal hstepNormal
      have hlowEq : (L10.add decimalBase limbNode.value
          (L10.ofNat decimalBase (digit * pairWeight (Shape.ofBits bits) node.depth))).toNat decimalBase =
          V + digit * pairWeight (Shape.ofBits bits) node.depth := by
        have hlt : V + digit * pairWeight (Shape.ofBits bits) node.depth < decimalBase ^ 10 := by omega
        rw [L10.toNat_add hrel.normal hstepNormal, hrelValue,
          L10.toNat_ofNat_of_lt decimalBase_pos (lt_of_le_of_lt (Nat.le_add_left _ _) hlt), Nat.mod_eq_of_lt hlt]
      have hwidth := middleWidth_le (Shape.ofBits bits) (fixed := node.depth + 1) (by omega)
      have hprefix := LimbTables.childPrefix_rel (plan := plan) hrelPrefix node.depth hdigit hlowNormal hlowEq
        (by omega)
      have hchildRel : ∀ {limbInfo : Option LPrefix} {info : Option Prefix},
          PrefixRel (V + digit * pairWeight (Shape.ofBits bits) node.depth) limbInfo info →
          NodeRel (Shape.ofBits bits)
            ⟨node.depth + 1, digit, L10.add decimalBase limbNode.value
              (L10.ofNat decimalBase (digit * pairWeight (Shape.ofBits bits) node.depth)), limbInfo⟩
            ⟨node.depth + 1, node.low + digit * 16 ^ node.depth, digit + 16 * node.top, digit, info⟩ := by
        intro limbInfo info hinfo
        refine ⟨rfl, rfl, ?_, ?_, hlowNormal, ?_, ?_⟩
        · exact lowNext_lt hrel.low hdigit
        · exact topNext_lt hrel.top hdigit
        · rw [hlowEq, hchildValue]
        · rw [← hchildValue]; exact hinfo
      generalize (LimbTables.build (Tables.build bits plan)).childPrefix limbNode.prefixInfo node.depth digit
        (L10.add decimalBase limbNode.value (L10.ofNat decimalBase (digit * pairWeight (Shape.ofBits bits) node.depth)))
        = limbInfo at hprefix
      generalize (Tables.build bits plan).childPrefixFast node.prefixInfo (node.depth + 1)
        (V + digit * pairWeight (Shape.ofBits bits) node.depth) = info at hprefix
      rcases limbInfo with _ | lp <;> rcases info with _ | p <;> simp only [PrefixRel] at hprefix
      · exact OutRel.descend (hchildRel (limbInfo := none) (info := none) trivial)
      · dsimp only
        have hrule1 := LimbTables.rule1Prunes_eq bits plan (lowNext := node.low + digit * 16 ^ node.depth)
          (fixed := node.depth + 1) (show PrefixRel _ (some lp) (some p) from hprefix)
          (by simp only [Shape.ofBits] at h; omega)
          (by rw [hchildValue]; exact child_mod _ (by omega))
        rw [hrule1]
        split_ifs
        · exact OutRel.pruned
        · exact OutRel.descend (hchildRel (limbInfo := some lp) (info := some p) hprefix)
  · unfold LimbTables.childOutcome Tables.childOutcomeFast
    simp only [ite_true, LimbTables.build_tables, Tables.build_shape, Tables.power16_eq]
    rw [hrel.depth]
    have hle : 16 ^ node.depth ≤ 16 ^ ((Shape.ofBits bits).hexLength - node.depth) :=
      Nat.pow_le_pow_right (by norm_num) (by omega)
    have hdvd : 16 ^ node.depth ∣ 16 ^ ((Shape.ofBits bits).hexLength - node.depth) :=
      Nat.pow_dvd_pow 16 (by omega)
    have hmod : limbNode.value.toNat decimalBase % 16 ^ node.depth = node.low := by
      rw [hrel.value]
      obtain ⟨c, hc⟩ := hdvd
      rw [hc, show node.top * (16 ^ node.depth * c) + node.low = node.low + 16 ^ node.depth * (node.top * c) by ring,
        Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt hrel.low]
    have hdiv : limbNode.value.toNat decimalBase / 16 ^ ((Shape.ofBits bits).hexLength - node.depth) = node.top := by
      rw [hrel.value, Nat.add_comm, Nat.add_mul_div_right _ _ (by positivity), Nat.div_eq_of_lt (by omega),
        Nat.zero_add]
    rw [hmod, hdiv]
    exact OutRel.leaf _

/-! ## The search -/

theorem Tables.childOutcomeFast_descend_depth (tables : Tables) (node : Node) (isLeaf : Bool) (value : ℕ)
    (base : Option (LevelCert × ℕ × List ℕ)) (digit : ℕ) (child : Node)
    (h : tables.childOutcomeFast node isLeaf value base digit = .descend child) : child.depth = node.depth + 1 := by
  unfold Tables.childOutcomeFast at h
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

theorem LimbTables.visit_eq {bits : ℕ} {plan : List PlanLevel}
    (hok : (LimbTables.build (Tables.build bits plan)).ok = true) : ∀ remaining (limbNode : LNode) (node : Node),
    NodeRel (Shape.ofBits bits) limbNode node → node.depth + remaining ≤ (Shape.ofBits bits).depthMax →
      (LimbTables.build (Tables.build bits plan)).visit remaining limbNode =
        (Tables.build bits plan).visitFast remaining node
  | 0, _, _, _, _ => by
    rw [LimbTables.visit, Tables.visitFast]
  | remaining + 1, limbNode, node, hrel, hdepth => by
    have hdepthMax : 2 * node.depth + 1 ≤ (Shape.ofBits bits).hexLength := by
      simp only [Shape.ofBits] at hdepth ⊢; omega
    rw [LimbTables.visit, Tables.visitFast, Tables.candidates_eq, viableDigits, List.range_eq_range']
    -- the digit loop is the sum over the viable digits
    have hloop : ∀ fuel digit, digit + fuel = 16 →
        (LimbTables.build (Tables.build bits plan)).visitDigits remaining limbNode
            ((LimbTables.build (Tables.build bits plan)).rule2Base limbNode) digit fuel =
          Count.sum (((List.range' digit fuel).filter fun d => childViable (Shape.ofBits bits) node.depth d
            node.previous).map fun d =>
            ((Tables.build bits plan).childOutcomeFast node (remaining == 0) ((Tables.build bits plan).nodeValue node)
              ((Tables.build bits plan).rule2Base node ((Tables.build bits plan).nodeValue node)) d).count
                ((Tables.build bits plan).visitFast remaining)) := by
      intro fuel
      induction fuel with
      | zero => intro digit _; rw [LimbTables.visitDigits]; rfl
      | succ fuel ih =>
        intro digit hsum
        rw [LimbTables.visitDigits, LimbTables.isViable_eq, hrel.depth, hrel.previous, List.range'_succ,
          List.filter_cons]
        simp only [Tables.build_shape]
        by_cases hviable : childViable (Shape.ofBits bits) node.depth digit node.previous = true
        · simp only [hviable, ite_true, List.map_cons, Count.sum]
          rw [ih (digit + 1) (by omega)]
          congr 1
          have hout := LimbTables.childOutcome_rel hok hrel (show digit < 16 by omega) (remaining == 0) hdepthMax
            (by
              intro hleaf
              cases remaining with
              | zero => simp at hleaf
              | succ r => simp only [Shape.ofBits] at hdepth ⊢; omega)
          generalize hL : (LimbTables.build (Tables.build bits plan)).childOutcome limbNode (remaining == 0)
            ((LimbTables.build (Tables.build bits plan)).rule2Base limbNode) digit = limbOutcome at hout ⊢
          generalize hN : (Tables.build bits plan).childOutcomeFast node (remaining == 0)
            ((Tables.build bits plan).nodeValue node)
            ((Tables.build bits plan).rule2Base node ((Tables.build bits plan).nodeValue node)) digit = outcome at hout ⊢
          cases hout with
          | skip => rfl
          | pruned => rfl
          | leaf hit => cases hit <;> rfl
          | descend hchild =>
            rename_i limbChild child
            have hchildDepth := (Tables.build bits plan).childOutcomeFast_descend_depth _ _ _ _ _ _ hN
            simp only [Outcome.count]
            rw [LimbTables.visit_eq hok remaining limbChild child hchild (by omega)]
        · simp only [hviable, Bool.false_eq_true, ite_false]
          exact ih (digit + 1) (by omega)
    exact hloop 16 0 rfl

theorem prefixRel_enter (value : ℕ) : ∀ info : Option Prefix,
    PrefixRel value (info.map fun info => (⟨info.exponent, info.length, (residuesOf info.reversed value).1,
      (residuesOf info.reversed value).2⟩ : LPrefix)) info
  | none => trivial
  | some info => by
    obtain ⟨n2, n5, c2, c5⟩ := residuesOf_spec info.reversed value
    exact ⟨rfl, rfl, n2, n5, c2, c5⟩

theorem LimbTables.enter_rel {bits : ℕ} {plan : List PlanLevel} (hbits : bits ≤ 512) {node : Node}
    (hlow : node.low < 16 ^ node.depth) (htop : node.top < 16 ^ node.depth)
    (hdepth : 2 * node.depth ≤ (Shape.ofBits bits).hexLength) :
    NodeRel (Shape.ofBits bits) ((LimbTables.build (Tables.build bits plan)).enter node) node := by
  have hV : (Tables.build bits plan).nodeValue node =
      node.top * 16 ^ ((Shape.ofBits bits).hexLength - node.depth) + node.low := by
    simp [Tables.nodeValue]
  have hVlt := value_lt hlow htop hdepth
  have hsixteen := sixteen_pow_bound hbits
  refine ⟨rfl, rfl, hlow, htop, L10.normal_ofNat decimalBase_pos _, ?_, ?_⟩
  · show (L10.ofNat decimalBase ((Tables.build bits plan).nodeValue node)).toNat decimalBase = _
    rw [hV, L10.toNat_ofNat_of_lt decimalBase_pos (by omega)]
  · rw [← hV]
    exact prefixRel_enter _ _

theorem LimbTables.visitEntry_eq (bits : ℕ) (plan : List PlanLevel) (remaining : ℕ) (node : Node)
    (hdepth : node.depth + remaining ≤ (Shape.ofBits bits).depthMax) :
    (LimbTables.build (Tables.build bits plan)).visitEntry remaining node =
      (Tables.build bits plan).visitFast remaining node := by
  unfold LimbTables.visitEntry
  split_ifs with h
  · simp only [Bool.and_eq_true, decide_eq_true_eq, LimbTables.build_tables, Tables.power16_eq] at h
    obtain ⟨⟨hok, hlow⟩, htop⟩ := h
    cases remaining with
    | zero => rw [LimbTables.visit, Tables.visitFast]
    | succ r =>
      exact LimbTables.visit_eq hok (r + 1) _ node
        (LimbTables.enter_rel (LimbTables.ok_spec hok).1 hlow htop (by
          have hbitsEq : (Tables.build bits plan).shape.bits = bits := rfl
          simp only [Shape.ofBits] at hdepth ⊢; omega))
        hdepth
  · rfl

theorem gatherTasks_get : ∀ tasks : List (Task Count), (gatherTasks tasks).get = tasks.map Task.get
  | [] => rfl
  | task :: rest => by
    simp only [gatherTasks, Task.bind, Task.map, List.map_cons]
    rw [gatherTasks_get rest]

theorem Outcome.task_get (outcome : Outcome) (below : Node → Task Count) :
    (outcome.task below).get = outcome.count (fun child => (below child).get) := by
  cases outcome with
  | descend child => simp [Outcome.task, Outcome.count, Task.map]
  | leaf hit => cases hit <;> rfl
  | skip => rfl
  | pruned => rfl

theorem LimbTables.visitParallel_get (bits : ℕ) (plan : List PlanLevel) (split : ℕ) : ∀ remaining node,
    node.depth + remaining ≤ (Shape.ofBits bits).depthMax →
      ((LimbTables.build (Tables.build bits plan)).visitParallel split remaining node).get =
        (Tables.build bits plan).visitFast remaining node
  | 0, node, _ => rfl
  | remaining + 1, node, hdepth => by
    unfold LimbTables.visitParallel
    split_ifs
    · exact LimbTables.visitEntry_eq bits plan (remaining + 1) node hdepth
    · simp only [Task.map, gatherTasks_get, List.map_map, LimbTables.build_tables]
      rw [Tables.visitFast]
      congr 1
      apply List.map_congr_left
      intro digit _
      simp only [Function.comp, Outcome.task_get]
      apply Outcome.count_congr
      intro child hchild
      have := (Tables.build bits plan).childOutcomeFast_descend_depth _ _ _ _ _ _ hchild
      exact LimbTables.visitParallel_get bits plan split remaining child (by omega)

theorem searchParallel_eq (plan : List PlanLevel) (split bits : ℕ) :
    searchParallel plan split bits = search plan bits := by
  unfold searchParallel search
  simp only [LimbTables.build_tables]
  rw [LimbTables.visitParallel_get bits plan split _ _ (by simp [Node.root])]
  exact Tables.visitFast_eq bits plan _ _ (by simp [Node.root])

end TriPal
