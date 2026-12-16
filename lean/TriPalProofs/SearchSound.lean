import TriPalProofs.FastEquality

/-!
# Soundness of checker version 2

Main results: `searchParallel_complete` (every positive tri-palindrome is among the hits of `searchParallel` at its
bit length, for any plan and any split depth) and `noHitsWithPlans_sound`. As for version 1, the proof follows the
integer's own path through the tree. New here:

* the carried decimal prefix is correct on that path (`PrefixOk`), whether rebuilt or extended;
* Rule 2 never discards the path: the deep part of `n` is a subset sum of the checker's own orbit masks
  (`deep_subsetSum`), and every window computed from those masks bounds all such subset sums
  (`windowStats_bound`), whatever the plan's multipliers;
* the task-parallel search returns the serial result (`visitParallel_get`).
-/

namespace TriPal

/-! ## Orbit classes inside one digit -/

/-- `h` is below `2^(4 - padding)` and its bits `t` and `3 - padding - t` agree. -/
def symmetricDigit (padding digit : ℕ) : Bool :=
  decide (digit < 2 ^ (4 - padding)) &&
    (List.range (4 - padding)).all fun position => digit.testBit position == digit.testBit (3 - padding - position)

theorem symmetricDigit_subsetSum_check : ∀ padding < 4, ∀ digit < 16,
    symmetricDigit padding digit = true → isSubsetSum (classMasks padding) digit = true := by
  decide

theorem Candidate.symmetricDigit_true {n bits : ℕ} (c : Candidate n bits) {k : ℕ} (hk : k < (bits + 3) / 4) :
    symmetricDigit (4 * ((bits + 3) / 4) - bits) (n / 16 ^ k % 16) = true := by
  have hb := c.bits_pos
  unfold symmetricDigit
  simp only [Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true, List.mem_range, beq_iff_eq]
  refine ⟨c.hexDigit_lt hk, fun position hposition => ?_⟩
  rw [testBit_hexDigit n k _ (by omega), testBit_hexDigit n k _ (by omega)]
  have hmirror : n.testBit (4 * k + position) = n.testBit (4 * ((bits + 3) / 4 - 1 - k) + position) := by
    rw [← testBit_hexDigit n k _ (by omega), c.hexMirror hk, testBit_hexDigit n _ _ (by omega)]
  rw [hmirror, c.binaryMirror (by omega)]
  congr 1
  omega

theorem Candidate.levelMasks_subsetSum {n bits : ℕ} (c : Candidate n bits) {k : ℕ} (hk : k < (bits + 3) / 4) :
    SubsetSum (levelMasks (Shape.ofBits bits) k) (n / 16 ^ k % 16 * pairWeight (Shape.ofBits bits) k) := by
  have hb := c.bits_pos
  apply SubsetSum.scale
  apply isSubsetSum_sound
  exact symmetricDigit_subsetSum_check _ (by simp only [Shape.ofBits]; omega) _ (Nat.mod_lt _ (by norm_num))
    (c.symmetricDigit_true hk)

/-! ## The deep part of `n` is a subset sum of the orbit masks -/

/-- The digits `k .. hexLength-1-k` of `n`, in place. -/
def deepValue (bits n k : ℕ) : ℕ := n / 16 ^ k % 16 ^ ((bits + 3) / 4 - 2 * k) * 16 ^ k

theorem Candidate.deepValue_step {n bits : ℕ} (c : Candidate n bits) {k : ℕ}
    (hk : k < (Shape.ofBits bits).depthMax) :
    deepValue bits n k = n / 16 ^ k % 16 * pairWeight (Shape.ofBits bits) k + deepValue bits n (k + 1) := by
  simp only [Shape.ofBits] at hk
  set L := (bits + 3) / 4 with hL
  unfold deepValue pairWeight
  simp only [Shape.ofBits, ← hL]
  by_cases hmiddle : 2 * k + 1 = L
  · simp only [hmiddle, beq_self_eq_true, ite_true]
    rw [show L - 2 * k = 1 by omega, show L - 2 * (k + 1) = 0 by omega, pow_one, pow_zero, Nat.mod_one]
    ring
  · have hne : (2 * k + 1 == L) = false := by simpa using hmiddle
    rw [hne]
    simp only [Bool.false_eq_true, ite_false]
    obtain ⟨m, hm⟩ : ∃ m, L - 2 * k = m + 2 := ⟨L - 2 * k - 2, by omega⟩
    rw [hm, show L - 2 * (k + 1) = m by omega]
    set a := n / 16 ^ k with ha
    have h1 : a % 16 ^ (m + 2) = a % 16 + 16 * (a / 16 % 16 ^ (m + 1)) := by
      rw [show 16 ^ (m + 2) = 16 * 16 ^ (m + 1) by ring, Nat.mod_mul]
    have h2 : a / 16 % 16 ^ (m + 1) = a / 16 % 16 ^ m + 16 ^ m * (a / 16 / 16 ^ m % 16) := Nat.mod_pow_succ
    have h3 : a / 16 = n / 16 ^ (k + 1) := by rw [ha, Nat.div_div_eq_div_mul, ← pow_succ]
    have h4 : a / 16 / 16 ^ m % 16 = a % 16 := by
      rw [h3, Nat.div_div_eq_div_mul, ← pow_add, show k + 1 + m = (bits + 3) / 4 - 1 - k by omega, ha,
        ← c.hexMirror (j := k) (by omega)]
    have h5 : 16 ^ (L - 1 - k) = 16 ^ k * 16 * 16 ^ m := by
      rw [← pow_succ, ← pow_add]
      congr 1
      omega
    rw [h1, h2, h4, h3, h5]
    ring

theorem Candidate.deep_subsetSum {n bits : ℕ} (c : Candidate n bits) : ∀ count k,
    k + count = (Shape.ofBits bits).depthMax →
      SubsetSum (masksFrom (Shape.ofBits bits) k count) (deepValue bits n k)
  | 0, k, h => by
    simp only [Shape.ofBits] at h
    have : (bits + 3) / 4 - 2 * k = 0 := by omega
    simp only [masksFrom, deepValue, this, pow_zero, Nat.mod_one, zero_mul]
    exact SubsetSum.nil
  | count + 1, k, h => by
    simp only [masksFrom]
    rw [c.deepValue_step (by omega)]
    exact SubsetSum.append (c.levelMasks_subsetSum (by simp only [Shape.ofBits] at h; omega))
      (c.deep_subsetSum count (k + 1) (by omega))

/-- `n` is its fixed digits plus its deep part. -/
theorem split_fixed {n bits : ℕ} {fixed : ℕ} (h : 2 * fixed ≤ (bits + 3) / 4) :
    n = n / 16 ^ ((bits + 3) / 4 - fixed) * 16 ^ ((bits + 3) / 4 - fixed) + n % 16 ^ fixed +
      deepValue bits n fixed := by
  set L := (bits + 3) / 4 with hL
  unfold deepValue
  rw [← hL]
  have hsplit : 16 ^ (L - fixed) = 16 ^ fixed * 16 ^ (L - 2 * fixed) := by
    rw [← pow_add]
    congr 1
    omega
  have hmod : n % 16 ^ (L - fixed) = n % 16 ^ fixed + 16 ^ fixed * (n / 16 ^ fixed % 16 ^ (L - 2 * fixed)) := by
    rw [hsplit, Nat.mod_mul]
  have hall := Nat.div_add_mod n (16 ^ (L - fixed))
  rw [Nat.mul_comm] at hall
  rw [Nat.mul_comm (n / 16 ^ fixed % 16 ^ (L - 2 * fixed))]
  omega

/-! ## The carried prefix -/

/-- `info` is the decimal prefix shared by `n`. -/
structure PrefixOk (n : ℕ) (info : Prefix) : Prop where
  quotient_eq : n / 10 ^ info.exponent = info.quotient
  quotient_pos : 0 < info.quotient
  length_eq : info.length = (Nat.digits 10 info.quotient).length
  reversed_eq : info.reversed = revLoop info.quotient info.length 0

theorem PrefixOk.suffix {n : ℕ} {info : Prefix} (h : PrefixOk n info) (hp : IsBasePalindrome 10 n) :
    n % 10 ^ info.length = info.reversed := by
  rw [h.reversed_eq, h.length_eq, revLoop_digits]
  exact decimal_suffix hp h.quotient_eq h.quotient_pos.ne'

/-- The low end of the child interval after `fixed` digits at each end. -/
def childLow (bits n fixed : ℕ) : ℕ :=
  n / 16 ^ ((bits + 3) / 4 - fixed) * 16 ^ ((bits + 3) / 4 - fixed) + n % 16 ^ fixed

theorem Candidate.childPrefix_ok {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel)
    {parent : Option Prefix} (hparent : ∀ info, parent = some info → PrefixOk n info) {fixed : ℕ}
    (h : 2 * fixed < (bits + 3) / 4) :
    ∀ info, (Tables.build bits plan).childPrefix parent fixed (childLow bits n fixed) = some info →
      PrefixOk n info := by
  intro info hinfo
  obtain ⟨hlo, hhi⟩ := c.mem_interval h
  unfold Tables.childPrefix at hinfo
  simp only [Tables.width_eq, Tables.power10_eq] at hinfo
  split at hinfo
  · simp at hinfo
  · rename_i exponent hexp
    obtain ⟨heq, hne⟩ := Tables.commonExponent_spec _ (Tables.power10_eq bits plan) _ _ _ _ _ hexp
    have hq : n / 10 ^ exponent = childLow bits n fixed / 10 ^ exponent := by
      apply le_antisymm
      · rw [heq]
        exact Nat.div_le_div_right hhi
      · exact Nat.div_le_div_right hlo
    set q := childLow bits n fixed / 10 ^ exponent with hqdef
    have hfull : PrefixOk n ⟨exponent, q, countDigits (Nat.log2 q + 1) q,
        revLoop q (countDigits (Nat.log2 q + 1) q) 0⟩ :=
      ⟨hq, Nat.pos_of_ne_zero hne, countDigits_log2 q, rfl⟩
    split at hinfo
    · obtain rfl := Option.some.inj hinfo
      exact hfull
    · rename_i above
      have habove := hparent above rfl
      split_ifs at hinfo with hle
      · obtain rfl := Option.some.inj hinfo
        have hdiv : q / 10 ^ (above.exponent - exponent) = above.quotient := by
          rw [← habove.quotient_eq, ← hq, Nat.div_div_eq_div_mul, ← pow_add]
          congr 2
          omega
        obtain ⟨hlength, hreversed⟩ := reversed_extend hdiv habove.quotient_pos
        refine ⟨hq, Nat.pos_of_ne_zero hne, ?_, ?_⟩
        · simp only
          rw [hlength, habove.length_eq]
        · simp only
          rw [habove.length_eq, hreversed, ← habove.length_eq, ← habove.reversed_eq]
      · obtain rfl := Option.some.inj hinfo
        exact hfull

/-! ## Rules 1 and 2 never discard the candidate's path -/

theorem Candidate.rule1Prunes_false {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) {info : Prefix}
    (hinfo : PrefixOk n info) (fixed : ℕ) :
    (Tables.build bits plan).rule1Prunes info fixed (n % 16 ^ fixed) = false := by
  unfold Tables.rule1Prunes
  simp only [Tables.power2_eq]
  set compared := min info.length (4 * fixed)
  have hdvd10 : 2 ^ compared ∣ 10 ^ info.length :=
    (pow_dvd_pow 2 (min_le_left _ _)).trans (pow_dvd_pow_of_dvd (by norm_num) _)
  have hdvd16 : 2 ^ compared ∣ 16 ^ fixed := by
    rw [show (16 : ℕ) = 2 ^ 4 by norm_num, ← pow_mul]
    exact pow_dvd_pow 2 (min_le_right _ _)
  rw [← hinfo.suffix c.tri.2.1, Nat.mod_mod_of_dvd _ hdvd10, Nat.mod_mod_of_dvd _ hdvd16]
  simp

/-- The node at depth `k` on the candidate's path. -/
structure NodeOk (bits n : ℕ) (node : Node) : Prop where
  low_eq : node.low = n % 16 ^ node.depth
  top_eq : node.top = n / 16 ^ ((bits + 3) / 4 - node.depth)
  previous_eq : 0 < node.depth → node.previous = n / 16 ^ (node.depth - 1) % 16
  prefix_ok : ∀ info, node.prefixInfo = some info → PrefixOk n info

theorem Candidate.rule2Prunes_false {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) {node : Node}
    (hnode : NodeOk bits n node) (h : 2 * (node.depth + 1) < (bits + 3) / 4) :
    (Tables.build bits plan).rule2Prunes node (childLow bits n (node.depth + 1)) = false := by
  unfold Tables.rule2Prunes
  split
  · rename_i info entry cert hinfo hfind
    have hprefix := hnode.prefix_ok info hinfo
    have hkey := List.find?_some hfind
    have hmem := List.mem_of_find?_eq_some hfind
    simp only [Tables.build, List.mem_map] at hmem
    obtain ⟨level, _, hlevel⟩ := hmem
    simp only [Prod.mk.injEq] at hlevel
    obtain ⟨hdepth, rfl⟩ := hlevel
    simp only [beq_iff_eq] at hkey
    rw [Bool.and_eq_false_iff]
    by_cases hK : level.exponent ≤ info.length
    · right
      rw [List.any_eq_false]
      intro window hwindow
      simp only [buildCert, List.mem_map] at hwindow
      obtain ⟨lambda, _, hw⟩ := hwindow
      set modulus := 5 ^ level.exponent with hmodulusDef
      have hmodulus : 0 < modulus := by positivity
      set y := deepValue bits n (node.depth + 1)
      have hsum : SubsetSum (deeperMasks (Shape.ofBits bits) (level.depth + 1)) y := by
        unfold deeperMasks
        rw [hdepth, hkey]
        apply c.deep_subsetSum
        simp only [Shape.ofBits] at h ⊢
        omega
      have hbound := windowStats_bound (lambda := lambda) hmodulus hsum
      have hdvd : modulus ∣ 10 ^ info.length :=
        (pow_dvd_pow_of_dvd (by norm_num : (5 : ℕ) ∣ 10) _).trans (pow_dvd_pow 10 hK)
      have hsplit := split_fixed (n := n) (bits := bits) (fixed := node.depth + 1) (by omega)
      have hcong : (childLow bits n (node.depth + 1) + y) % modulus = info.reversed % modulus := by
        unfold childLow
        rw [← hsplit, ← hprefix.suffix c.tri.2.1, Nat.mod_mod_of_dvd _ hdvd]
      have key : ¬ (window.bound < (window.lambda *
          ((info.reversed % modulus + modulus - childLow bits n (node.depth + 1) % modulus) % modulus) +
            window.shift) % modulus) := by
        rw [← hw, ← target_eq hmodulus hcong, Nat.add_mod, Nat.mul_mod, Nat.mod_mod, ← Nat.mul_mod, ← Nat.add_mod]
        exact not_lt.mpr hbound
      have hmod : (buildCert (Shape.ofBits bits) level).modulus = modulus := rfl
      simpa [hmod] using key
    · left
      simp only [buildCert]
      exact decide_eq_false hK
  · rfl

/-! ## The candidate's own child -/

theorem Candidate.childOutcome_leaf {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) {node : Node}
    (hnode : NodeOk bits n node) (hleaf : node.depth + 1 = (Shape.ofBits bits).depthMax) :
    (Tables.build bits plan).childOutcome node true (n / 16 ^ node.depth % 16) = .leaf (some n) := by
  have hb := c.bits_pos
  unfold Tables.childOutcome
  simp only [Shape.ofBits] at hleaf
  have hd : node.depth < (bits + 3) / 4 := by omega
  simp only [Tables.build_shape, Tables.power16_eq, hnode.low_eq, hnode.top_eq, low_step, c.top_step hd,
    ite_true, leafValue, Shape.ofBits]
  rw [leaf_value_eq n _ _ (by omega), (isTriPalindrome_iff n).mpr c.tri,
    (isPalindromeIn_iff 10 n (by norm_num)).mpr c.tri.2.1, leafQuickTest_true c.tri.2.1]
  simp

theorem Candidate.childOutcome_descend {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) {node : Node}
    (hnode : NodeOk bits n node) (hinner : node.depth + 1 < (Shape.ofBits bits).depthMax) :
    ∃ child, (Tables.build bits plan).childOutcome node false (n / 16 ^ node.depth % 16) = .descend child ∧
      child.depth = node.depth + 1 ∧ NodeOk bits n child := by
  have hb := c.bits_pos
  simp only [Shape.ofBits] at hinner
  have hd : node.depth < (bits + 3) / 4 := by omega
  have h2 : 2 * (node.depth + 1) < (bits + 3) / 4 := by omega
  have hrule2 := c.rule2Prunes_false plan hnode h2
  have hprefix := c.childPrefix_ok plan hnode.prefix_ok h2
  unfold childLow at hrule2 hprefix
  unfold Tables.childOutcome
  simp only [Tables.build_shape, Tables.power16_eq, hnode.low_eq, hnode.top_eq, low_step, c.top_step hd,
    Bool.false_eq_true, ite_false, Shape.ofBits] at hrule2 hprefix ⊢
  rw [hrule2]
  simp only [Bool.false_eq_true, ite_false]
  have hok : ∀ info : Option Prefix, (∀ i, info = some i → PrefixOk n i) →
      NodeOk bits n ⟨node.depth + 1, n % 16 ^ (node.depth + 1), n / 16 ^ ((bits + 3) / 4 - (node.depth + 1)),
        n / 16 ^ node.depth % 16, info⟩ := fun info hi =>
    ⟨rfl, rfl, fun _ => by simp, hi⟩
  split
  · exact ⟨_, rfl, rfl, hok none (by simp)⟩
  · rename_i info hinfo
    have hinfoOk := hprefix info hinfo
    rw [c.rule1Prunes_false plan hinfoOk]
    exact ⟨_, rfl, rfl, hok (some info) (fun i hi => by cases hi; exact hinfoOk)⟩

/-! ## The search finds the candidate -/

theorem mem_count_sum (value : ℕ) : ∀ counts : List Count,
    value ∈ (Count.sum counts).hits ↔ ∃ count ∈ counts, value ∈ count.hits
  | [] => by simp [Count.sum, Count.empty]
  | count :: rest => by simp [Count.sum, Count.append, mem_count_sum value rest]

theorem Candidate.mem_visit2 {n bits : ℕ} (c : Candidate n bits) (plan : List PlanLevel) :
    ∀ remaining (node : Node), node.depth + (remaining + 1) = (Shape.ofBits bits).depthMax →
      NodeOk bits n node → n ∈ ((Tables.build bits plan).visit (remaining + 1) node).hits := by
  intro remaining
  induction remaining with
  | zero =>
    intro node hdepth hnode
    rw [Tables.visit, mem_count_sum]
    refine ⟨_, List.mem_map.mpr ⟨n / 16 ^ node.depth % 16, ?_, rfl⟩, ?_⟩
    · rw [Tables.candidates_eq, viableDigits, List.mem_filter, List.mem_range]
      exact ⟨Nat.mod_lt _ (by norm_num), c.childViable_true (by omega) hnode.previous_eq⟩
    · rw [show (0 == 0) = true from rfl, c.childOutcome_leaf plan hnode (by omega)]
      simp [Outcome.count]
  | succ remaining ih =>
    intro node hdepth hnode
    rw [Tables.visit, mem_count_sum]
    refine ⟨_, List.mem_map.mpr ⟨n / 16 ^ node.depth % 16, ?_, rfl⟩, ?_⟩
    · rw [Tables.candidates_eq, viableDigits, List.mem_filter, List.mem_range]
      exact ⟨Nat.mod_lt _ (by norm_num), c.childViable_true (by omega) hnode.previous_eq⟩
    · obtain ⟨child, hchild, hchildDepth, hchildOk⟩ := c.childOutcome_descend plan hnode (by omega)
      rw [show (remaining + 1 == 0) = false from rfl, hchild]
      simp only [Outcome.count]
      exact ih child (by omega) hchildOk

/-! ## Parallel equals serial -/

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

theorem Tables.visitParallel_get (tables : Tables) (split : ℕ) : ∀ remaining node,
    (tables.visitParallel split remaining node).get = tables.visitFast remaining node
  | 0, node => rfl
  | remaining + 1, node => by
    unfold Tables.visitParallel
    split_ifs
    · rfl
    · simp only [Task.map, gatherTasks_get, List.map_map]
      rw [Tables.visitFast]
      congr 1
      apply List.map_congr_left
      intro digit _
      simp only [Function.comp, Outcome.task_get]
      congr 1
      funext child
      exact Tables.visitParallel_get tables split remaining child

theorem searchParallel_eq (plan : List PlanLevel) (split bits : ℕ) :
    searchParallel plan split bits = search plan bits := by
  unfold searchParallel search
  simp only
  rw [Tables.visitParallel_get]
  exact Tables.visitFast_eq bits plan _ _ (by simp [Node.root])

/-! ## Completeness and the range theorem -/

theorem search_complete {n : ℕ} (hpos : 0 < n) (h : IsTriPalindrome n) (plan : List PlanLevel) :
    n ∈ (search plan (Nat.digits 2 n).length).hits := by
  have c : Candidate n (Nat.digits 2 n).length := ⟨hpos, rfl, h⟩
  have hb := c.bits_pos
  unfold search
  have hmax : 0 < (Shape.ofBits (Nat.digits 2 n).length).depthMax := by
    simp only [Shape.ofBits]
    omega
  obtain ⟨remaining, hr⟩ : ∃ remaining, (Shape.ofBits (Nat.digits 2 n).length).depthMax = remaining + 1 :=
    ⟨_, (Nat.succ_pred_eq_of_pos hmax).symm⟩
  have hroot : NodeOk (Nat.digits 2 n).length n Node.root := by
    refine ⟨by simp only [Node.root, pow_zero, Nat.mod_one], ?_, fun h => absurd h (lt_irrefl 0), fun info h => by simp [Node.root] at h⟩
    simp only [Node.root, Nat.sub_zero]
    exact (Nat.div_eq_of_lt c.upper16).symm
  have := c.mem_visit2 plan remaining Node.root (by simp [Node.root, hr]) hroot
  simp only [Tables.build_shape]
  rwa [hr]

theorem searchParallel_complete {n : ℕ} (hpos : 0 < n) (h : IsTriPalindrome n) (plan : List PlanLevel)
    (split : ℕ) : n ∈ (searchParallel plan split (Nat.digits 2 n).length).hits := by
  rw [searchParallel_eq]
  exact search_complete hpos h plan

theorem noHitsWithPlans_sound {plans : ℕ → List PlanLevel} {split first count : ℕ} (hfirst : 0 < first)
    (h : noHitsWithPlans plans split first count = true) (n : ℕ) (h1 : 2 ^ (first - 1) ≤ n)
    (h2 : n < 2 ^ (first + count - 1)) : ¬ IsTriPalindrome n := by
  intro htri
  have hpos : 0 < n := lt_of_lt_of_le (by positivity) h1
  have hlen1 := (Nat.lt_digits_length_iff (b := 2) (by norm_num) n).mpr h1
  have hlen2 := (Nat.digits_length_le_iff (b := 2) (by norm_num) n).mpr h2
  unfold noHitsWithPlans at h
  rw [List.all_eq_true] at h
  have hmem := h (Nat.digits 2 n).length (List.mem_range'_1.mpr ⟨by omega, by omega⟩)
  rw [List.isEmpty_iff] at hmem
  have := searchParallel_complete hpos htri (plans (Nat.digits 2 n).length) split
  rw [hmem] at this
  simp at this

end TriPal
