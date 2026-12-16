import TriPalProofs.SearchSound

/-!
# Frontier chunks cover a bit length

`chunkClear plan split bits depth start stop last` checks the subtrees of a slice of the depth-`depth` frontier.
`chunkClear_compose` glues adjacent slices, and `chunkClear_sound` turns the whole frontier (slice `[0, end)`) into
the statement that no tri-palindrome has `bits` binary digits. So a bit length can be certified by several
`native_decide` chunk theorems plus a kernel-checked chain of `chunkClear_compose`.
-/

namespace TriPal

/-- No tri-palindrome has exactly `bits` binary digits. -/
def BitLengthClear (bits : ℕ) : Prop :=
  ∀ n, 0 < n → (Nat.digits 2 n).length = bits → ¬ IsTriPalindrome n

theorem Candidate.mem_frontier {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) :
    ∀ levels (node : Node), node.depth + levels < (Shape.ofBits bits).depthMax → NodeOk bits n node →
      ∃ other ∈ (Tables.build bits plan).frontier levels node,
        other.depth = node.depth + levels ∧ NodeOk bits n other
  | 0, node, _, hnode => ⟨node, by simp [Tables.frontier], rfl, hnode⟩
  | levels + 1, node, h, hnode => by
    obtain ⟨child, hchild, hdepth, hok⟩ := c.childOutcome_descend plan hnode (by omega)
    obtain ⟨other, hmem, hotherDepth, hotherOk⟩ := c.mem_frontier plan levels child (by omega) hok
    refine ⟨other, ?_, by omega, hotherOk⟩
    rw [Tables.frontier, List.mem_flatMap]
    refine ⟨n / 16 ^ node.depth % 16, ?_, ?_⟩
    · rw [Tables.candidates_eq, viableDigits, List.mem_filter, List.mem_range]
      exact ⟨Nat.mod_lt _ (by norm_num), c.childViable_true (by omega) hnode.previous_eq⟩
    · rw [hchild]
      exact hmem

theorem chunkClear_iff (plan : List PlanLevel) (split bits depth start stop : ℕ) (last : Bool) :
    chunkClear plan split bits depth start stop last = true ↔
      depth < (Tables.build bits plan).shape.depthMax ∧
        ∀ node ∈ (if last then ((Tables.build bits plan).frontier depth Node.root).drop start
          else (((Tables.build bits plan).frontier depth Node.root).drop start).take (stop - start)),
          ((LimbTables.build (Tables.build bits plan)).visitParallel split
            ((Tables.build bits plan).shape.depthMax - depth) node).get.hits.isEmpty = true := by
  unfold chunkClear
  simp only [Bool.and_eq_true, gatherTasks_get, List.all_map, List.all_eq_true, Function.comp,
    LimbTables.build_tables]
  exact and_congr_left' decide_eq_true_iff

/-- Two adjacent chunks make one. -/
theorem chunkClear_compose {plan : List PlanLevel} {split bits depth start stop : ℕ} (hle : start ≤ stop)
    (first : chunkClear plan split bits depth start stop false = true)
    (rest : chunkClear plan split bits depth stop 0 true = true) :
    chunkClear plan split bits depth start 0 true = true := by
  rw [chunkClear_iff] at first rest ⊢
  refine ⟨first.1, ?_⟩
  intro node hnode
  simp only [Bool.false_eq_true, ite_false, ite_true] at first rest hnode
  set nodes := (Tables.build bits plan).frontier depth Node.root
  have hsplit : nodes.drop start = (nodes.drop start).take (stop - start) ++ nodes.drop stop := by
    conv_lhs => rw [← List.take_append_drop (stop - start) (nodes.drop start)]
    rw [List.drop_drop, show start + (stop - start) = stop by omega]
  rw [hsplit, List.mem_append] at hnode
  rcases hnode with h | h
  · exact first.2 node h
  · exact rest.2 node h

/-- The whole frontier clear means the bit length is clear. -/
theorem chunkClear_sound {plan : List PlanLevel} {split bits depth : ℕ}
    (h : chunkClear plan split bits depth 0 0 true = true) : BitLengthClear bits := by
  intro n hpos hbits htri
  have c : Candidate n bits := ⟨hpos, hbits, htri⟩
  rw [chunkClear_iff] at h
  obtain ⟨hdepth, hall⟩ := h
  simp only [Tables.build_shape] at hdepth hall
  have hroot : NodeOk bits n Node.root := by
    refine ⟨by simp only [Node.root, pow_zero, Nat.mod_one], ?_, fun h => absurd h (lt_irrefl 0),
      fun info h => by simp [Node.root] at h⟩
    simp only [Node.root, Nat.sub_zero]
    exact (Nat.div_eq_of_lt c.upper16).symm
  obtain ⟨node, hmem, hnodeDepth, hnodeOk⟩ := c.mem_frontier plan depth Node.root (by simp [Node.root]; omega) hroot
  simp only [ite_true, List.drop_zero] at hall
  have hclear := hall node hmem
  rw [LimbTables.visitParallel_get bits plan split _ _ (by simp [Node.root] at hnodeDepth; omega),
    Tables.visitFast_eq bits plan _ _ (by simp [Node.root] at hnodeDepth; omega), List.isEmpty_iff] at hclear
  obtain ⟨remaining, hremaining⟩ : ∃ remaining, (Shape.ofBits bits).depthMax - depth = remaining + 1 :=
    ⟨(Shape.ofBits bits).depthMax - depth - 1, by omega⟩
  rw [hremaining] at hclear
  have := c.mem_visit2 plan remaining node (by simp [Node.root] at hnodeDepth; omega) hnodeOk
  rw [hclear] at this
  simp at this

/-- A bit length checked in one piece by `noHitsWithPlans`. -/
theorem noHitsWithPlans_single {plans : ℕ → List PlanLevel} {split bits : ℕ} (hbits : 0 < bits)
    (h : noHitsWithPlans plans split bits 1 = true) : BitLengthClear bits := by
  intro n hpos hlen htri
  obtain ⟨b1, b2⟩ := digits_length_bounds (b := 2) (by norm_num) hlen hpos
  exact noHitsWithPlans_sound (first := bits) (count := 1) hbits h n b1 (by simpa using b2) htri

/-- Consecutive clear bit lengths give a range. -/
theorem range_of_bitLengths {first count : ℕ} (hfirst : 0 < first)
    (h : ∀ bits, first ≤ bits → bits < first + count → BitLengthClear bits) (n : ℕ) (h1 : 2 ^ (first - 1) ≤ n)
    (h2 : n < 2 ^ (first + count - 1)) : ¬ IsTriPalindrome n := by
  have hpos : 0 < n := lt_of_lt_of_le (by positivity) h1
  have hlen1 := (Nat.lt_digits_length_iff (b := 2) (by norm_num) n).mpr h1
  have hlen2 := (Nat.digits_length_le_iff (b := 2) (by norm_num) n).mpr h2
  exact h _ (by omega) (by omega) n hpos rfl

end TriPal
