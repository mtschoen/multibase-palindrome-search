import TriPalChecker.Tree
import TriPalProofs.DigitsBridge
import TriPalProofs.DigitFacts

/-!
# Soundness of the pruned tree search

Main result: `searchBitLength_complete`, every positive tri-palindrome with `bits` binary digits is among the hits
of `searchBitLength bits`. The proof follows the path of that integer through the tree: at depth `k` the node is
`(n % 16^k, n / 16^(hexLength-k))`, the integer's own next hex digit passes the viability filter, Rule 1 does not
discard it, and at the leaf the full palindrome test accepts it. No orbit theory is needed beyond the fact that every
hex digit of a binary and hex palindrome is below `2^(4 - padding)` (`hexDigit_lt`).
-/

namespace TriPal

/-! ## Tally bookkeeping -/

theorem mem_sum_hits (value : ℕ) : ∀ tallies : List Tally,
    value ∈ (Tally.sum tallies).hits ↔ ∃ tally ∈ tallies, value ∈ tally.hits
  | [] => by simp [Tally.sum, Tally.empty]
  | tally :: rest => by
    simp [Tally.sum, Tally.append, mem_sum_hits value rest]

/-! ## The candidate integer -/

/-- A positive tri-palindrome with exactly `bits` binary digits. -/
structure Candidate (n bits : ℕ) : Prop where
  pos : 0 < n
  binaryLength : (Nat.digits 2 n).length = bits
  tri : IsTriPalindrome n

namespace Candidate

variable {n bits : ℕ} (c : Candidate n bits)
include c

theorem bits_pos : 0 < bits := by
  rw [← c.binaryLength]
  exact List.length_pos_of_ne_nil (Nat.digits_ne_nil_iff_ne_zero.mpr c.pos.ne')

theorem lower : 2 ^ (bits - 1) ≤ n := (digits_length_bounds (by norm_num) c.binaryLength c.pos).1

theorem upper : n < 2 ^ bits := (digits_length_bounds (by norm_num) c.binaryLength c.pos).2

theorem upper16 : n < 16 ^ ((bits + 3) / 4) := by
  have := c.upper
  calc n < 2 ^ bits := this
    _ ≤ 2 ^ (4 * ((bits + 3) / 4)) := Nat.pow_le_pow_right (by norm_num) (by omega)
    _ = 16 ^ ((bits + 3) / 4) := by rw [pow_mul]; norm_num

theorem hexLength : (Nat.digits 16 n).length = (bits + 3) / 4 := by
  have hb := c.bits_pos
  apply digits_length_eq_of_bounds (by norm_num) _ c.upper16 (by omega)
  calc 16 ^ ((bits + 3) / 4 - 1) = 2 ^ (4 * ((bits + 3) / 4 - 1)) := by rw [pow_mul]; norm_num
    _ ≤ 2 ^ (bits - 1) := Nat.pow_le_pow_right (by norm_num) (by omega)
    _ ≤ n := c.lower

theorem binaryMirror {s : ℕ} (hs : s < bits) : n.testBit s = n.testBit (bits - 1 - s) := by
  have h := digit_mirror (by norm_num) c.tri.1 (i := s) (by rw [c.binaryLength]; exact hs)
  rw [c.binaryLength] at h
  rw [Nat.testBit_eq_decide_div_mod_eq, Nat.testBit_eq_decide_div_mod_eq, h]

theorem hexMirror {j : ℕ} (hj : j < (bits + 3) / 4) :
    n / 16 ^ j % 16 = n / 16 ^ ((bits + 3) / 4 - 1 - j) % 16 := by
  have h := digit_mirror (by norm_num) c.tri.2.2 (i := j) (by rw [c.hexLength]; exact hj)
  rwa [c.hexLength] at h

theorem testBit_high {s : ℕ} (hs : bits ≤ s) : n.testBit s = false :=
  Nat.testBit_lt_two_pow (lt_of_lt_of_le c.upper (Nat.pow_le_pow_right (by norm_num) hs))

/-- The high bits (positions `t >= 4 - padding`) of every hex digit are zero. -/
theorem highBitsZero : ∀ j, j < (bits + 3) / 4 → ∀ t, 4 - (4 * ((bits + 3) / 4) - bits) ≤ t → t < 4 →
    n.testBit (4 * j + t) = false
  | 0, hj, t, ht1, ht2 => by
    rw [← testBit_hexDigit n 0 t ht2, c.hexMirror hj, testBit_hexDigit n _ t ht2]
    exact c.testBit_high (by omega)
  | j + 1, hj, t, ht1, ht2 => by
    rw [← testBit_hexDigit n (j + 1) t ht2, c.hexMirror hj, testBit_hexDigit n _ t ht2]
    rw [c.binaryMirror (by omega)]
    have := highBitsZero j (by omega) (7 - (4 * ((bits + 3) / 4) - bits) - t) (by omega) (by omega)
    rw [← this]
    congr 1
    omega

theorem hexDigit_lt {j : ℕ} (hj : j < (bits + 3) / 4) :
    n / 16 ^ j % 16 < 2 ^ (4 - (4 * ((bits + 3) / 4) - bits)) := by
  apply Nat.lt_pow_two_of_testBit
  intro i hi
  by_cases hi4 : i < 4
  · rw [testBit_hexDigit n j i hi4]
    exact c.highBitsZero j hj i hi hi4
  · apply Nat.testBit_lt_two_pow
    calc n / 16 ^ j % 16 < 16 := Nat.mod_lt _ (by norm_num)
      _ = 2 ^ 4 := by norm_num
      _ ≤ 2 ^ i := Nat.pow_le_pow_right (by norm_num) (by omega)

end Candidate

/-! ## Interval of a node -/

theorem mod_le_repeatDigit (digit : ℕ) : ∀ count value, (∀ i < count, value / 16 ^ i % 16 ≤ digit) →
    value % 16 ^ count ≤ repeatDigit digit count
  | 0, value, _ => by simp [repeatDigit, Nat.mod_one]
  | count + 1, value, h => by
    rw [pow_succ', Nat.mod_mul, repeatDigit]
    have h0 := h 0 (by omega)
    simp only [pow_zero, Nat.div_one] at h0
    have hrest := mod_le_repeatDigit digit count (value / 16) (by
      intro i hi
      rw [Nat.div_div_eq_div_mul, ← pow_succ']
      exact h (i + 1) (by omega))
    omega

theorem repeatDigit_mul_fifteen (digit : ℕ) : ∀ count,
    15 * repeatDigit digit count + digit = digit * 16 ^ count
  | 0 => by simp [repeatDigit]
  | count + 1 => by
    have ih := repeatDigit_mul_fifteen digit count
    rw [repeatDigit, pow_succ]
    nlinarith

theorem repeatDigit_eq (digit count : ℕ) : repeatDigit digit count = digit * (16 ^ count - 1) / 15 := by
  have h := repeatDigit_mul_fifteen digit count
  rw [Nat.mul_sub_one, ← h, Nat.add_sub_cancel, Nat.mul_div_cancel_left _ (by norm_num)]

/-- The checker's closed form of the middle width. -/
theorem middleWidth_eq (shape : Shape) (fixed : ℕ) :
    middleWidth shape fixed =
      16 ^ fixed * repeatDigit (2 ^ (4 - shape.padding) - 1) (shape.hexLength - 2 * fixed) := by
  rw [middleWidth, repeatDigit_eq]

/-- `n` lies in the interval of its node once `fixed` digits are fixed at each end. -/
theorem Candidate.mem_interval {n bits : ℕ} (c : Candidate n bits) {fixed : ℕ}
    (h : 2 * fixed < (bits + 3) / 4) :
    n / 16 ^ ((bits + 3) / 4 - fixed) * 16 ^ ((bits + 3) / 4 - fixed) + n % 16 ^ fixed ≤ n ∧
      n ≤ n / 16 ^ ((bits + 3) / 4 - fixed) * 16 ^ ((bits + 3) / 4 - fixed) + n % 16 ^ fixed +
        middleWidth (Shape.ofBits bits) fixed := by
  set L := (bits + 3) / 4 with hL
  have hsplit : 16 ^ (L - fixed) = 16 ^ fixed * 16 ^ (L - 2 * fixed) := by
    rw [← pow_add]
    congr 1
    omega
  have hmod : n % 16 ^ (L - fixed) = n % 16 ^ fixed + 16 ^ fixed * (n / 16 ^ fixed % 16 ^ (L - 2 * fixed)) := by
    rw [hsplit, Nat.mod_mul]
  have hall := Nat.div_add_mod n (16 ^ (L - fixed))
  have hmid : n / 16 ^ fixed % 16 ^ (L - 2 * fixed) ≤
      repeatDigit (2 ^ (4 - (4 * L - bits)) - 1) (L - 2 * fixed) := by
    apply mod_le_repeatDigit
    intro i hi
    rw [Nat.div_div_eq_div_mul, ← pow_add]
    have := c.hexDigit_lt (j := fixed + i) (by omega)
    rw [← hL] at this
    omega
  have hwidth : middleWidth (Shape.ofBits bits) fixed =
      16 ^ fixed * repeatDigit (2 ^ (4 - (4 * L - bits)) - 1) (L - 2 * fixed) := middleWidth_eq _ _
  rw [hwidth]
  have hmul := Nat.mul_le_mul_left (16 ^ fixed) hmid
  constructor
  · rw [Nat.mul_comm] at hall
    omega
  · rw [Nat.mul_comm] at hall
    omega

/-! ## Rule 1 never discards the candidate's node -/

theorem commonExponent_spec (low high : ℕ) : ∀ fuel exponent result,
    commonExponent low high fuel exponent = some result →
      low / 10 ^ result = high / 10 ^ result ∧ low / 10 ^ result ≠ 0
  | 0, _, _, h => by simp [commonExponent] at h
  | fuel + 1, exponent, result, h => by
    simp only [commonExponent, beq_iff_eq] at h
    split_ifs at h with h1 h2
    · obtain rfl := Option.some.inj h
      exact ⟨h1, h2⟩
    · exact commonExponent_spec low high fuel (exponent + 1) result h

theorem Candidate.twoAdicPrune_false {n bits : ℕ} (c : Candidate n bits) {fixed : ℕ}
    (h : 2 * fixed < (bits + 3) / 4) :
    twoAdicPrune (Shape.ofBits bits) fixed (n % 16 ^ fixed) (n / 16 ^ ((bits + 3) / 4 - fixed)) = false := by
  obtain ⟨hlo, hhi⟩ := c.mem_interval h
  unfold twoAdicPrune
  simp only [Shape.ofBits] at hlo hhi ⊢
  split
  · rfl
  · rename_i exponent hexp
    obtain ⟨heq, hne⟩ := commonExponent_spec _ _ _ _ _ hexp
    set low := n / 16 ^ ((bits + 3) / 4 - fixed) * 16 ^ ((bits + 3) / 4 - fixed) + n % 16 ^ fixed
    have hq : n / 10 ^ exponent = low / 10 ^ exponent := by
      apply le_antisymm
      · rw [heq]
        exact Nat.div_le_div_right hhi
      · exact Nat.div_le_div_right hlo
    rw [digitList_eq _ _ (by norm_num), valueOfDigits_eq]
    have hsuffix := decimal_suffix c.tri.2.1 hq hne
    set q := low / 10 ^ exponent
    set p := (Nat.digits 10 q).length
    set compared := min p (4 * fixed)
    rw [← hsuffix]
    have hdvd10 : 2 ^ compared ∣ 10 ^ p :=
      (pow_dvd_pow 2 (min_le_left _ _)).trans (pow_dvd_pow_of_dvd (by norm_num) p)
    have hdvd16 : 2 ^ compared ∣ 16 ^ fixed := by
      rw [show (16 : ℕ) = 2 ^ 4 by norm_num, ← pow_mul]
      exact pow_dvd_pow 2 (min_le_right _ _)
    rw [Nat.mod_mod_of_dvd _ hdvd10, Nat.mod_mod_of_dvd _ hdvd16]
    simp

/-! ## The candidate's own child passes the viability filter -/

theorem Candidate.childViable_true {n bits : ℕ} (c : Candidate n bits) {depth previous : ℕ}
    (h : depth < (Shape.ofBits bits).depthMax) (hprevious : 0 < depth → previous = n / 16 ^ (depth - 1) % 16) :
    childViable (Shape.ofBits bits) depth (n / 16 ^ depth % 16) previous = true := by
  simp only [Shape.ofBits] at h ⊢
  have hb := c.bits_pos
  set L := (bits + 3) / 4 with hL
  have hdepth : depth < L := by omega
  set digit := n / 16 ^ depth % 16 with hdigit
  have hdigitLow : ∀ t < 4, digit.testBit t = n.testBit (4 * depth + t) := fun t ht => testBit_hexDigit n depth t ht
  have hdigitHigh : ∀ t < 4, digit.testBit t = n.testBit (4 * (L - 1 - depth) + t) := by
    intro t ht
    rw [hdigit, c.hexMirror hdepth, testBit_hexDigit n _ t ht]
  unfold childViable mirrorBitsAgree
  simp only [Bool.and_eq_true, Bool.or_eq_true, List.all_eq_true, List.mem_range, bne_iff_ne, ne_eq,
    decide_eq_true_eq]
  constructor
  · by_cases hd : depth = 0
    · right
      subst hd
      rw [hdigit, c.hexMirror hdepth, Nat.mod_eq_of_lt (by
        rw [Nat.div_lt_iff_lt_mul (by positivity), ← pow_succ']
        have := c.upper16
        rwa [show L - 1 - 0 + 1 = L by omega])]
      rw [Nat.le_div_iff_mul_le (by positivity)]
      calc 2 ^ (3 - (4 * L - bits)) * 16 ^ (L - 1 - 0)
          = 2 ^ (3 - (4 * L - bits)) * 2 ^ (4 * (L - 1 - 0)) := by rw [pow_mul]; norm_num
        _ = 2 ^ (bits - 1) := by rw [← pow_add]; congr 1; omega
        _ ≤ n := c.lower
    · left
      exact hd
  · intro t ht
    rw [hdigitHigh t ht]
    split_ifs with hsite
    · simp [c.testBit_high hsite]
    · rw [c.binaryMirror (by omega)]
      unfold lowBitAt
      split_ifs with hposition
      · rw [hdigitLow _ (by omega)]
        simp only [beq_iff_eq]
        congr 1
        omega
      · rw [hprevious (by omega), testBit_hexDigit n _ _ (by omega)]
        simp only [beq_iff_eq]
        congr 1
        omega

/-! ## Moving to the child and the leaf value -/

theorem low_step (n depth : ℕ) :
    n % 16 ^ depth + n / 16 ^ depth % 16 * 16 ^ depth = n % 16 ^ (depth + 1) := by
  rw [Nat.mod_pow_succ, Nat.mul_comm]

theorem Candidate.top_step {n bits : ℕ} (c : Candidate n bits) {depth : ℕ} (h : depth < (bits + 3) / 4) :
    n / 16 ^ depth % 16 + 16 * (n / 16 ^ ((bits + 3) / 4 - depth)) =
      n / 16 ^ ((bits + 3) / 4 - (depth + 1)) := by
  rw [c.hexMirror h]
  have hpow : 16 ^ ((bits + 3) / 4 - depth) = 16 ^ ((bits + 3) / 4 - 1 - depth) * 16 := by
    rw [← pow_succ]
    congr 1
    omega
  rw [hpow, ← Nat.div_div_eq_div_mul, show (bits + 3) / 4 - (depth + 1) = (bits + 3) / 4 - 1 - depth by omega]
  exact Nat.mod_add_div _ _

theorem leaf_value_eq (n hexLength fixed : ℕ) (h : hexLength - fixed ≤ fixed) :
    n / 16 ^ (hexLength - fixed) * 16 ^ (hexLength - fixed) + n % 16 ^ fixed % 16 ^ (hexLength - fixed) = n := by
  rw [Nat.mod_mod_of_dvd _ (pow_dvd_pow 16 h), Nat.mul_comm]
  exact Nat.div_add_mod n _

/-! ## The leaf filter accepts a decimal palindrome -/

theorem lastDigitMatchesLeading_true {n : ℕ} (hp : IsBasePalindrome 10 n) (exponent : ℕ) :
    lastDigitMatchesLeading n exponent = true := by
  unfold lastDigitMatchesLeading
  by_cases hb : 10 ^ exponent ≤ n ∧ n < 10 ^ (exponent + 1)
  · obtain ⟨h1, h2⟩ := hb
    have hpos : 0 < n := lt_of_lt_of_le (by positivity) h1
    have hlen := digits_length_eq_of_bounds (b := 10) (len := exponent + 1) (by norm_num) (by simpa using h1) h2
      (by omega)
    have hmirror := digit_mirror (by norm_num) hp (i := 0) (by omega)
    rw [hlen] at hmirror
    have hlt : n / 10 ^ exponent < 10 := by
      rw [Nat.div_lt_iff_lt_mul (by positivity), ← pow_succ']
      exact h2
    simp only [pow_zero, Nat.div_one, Nat.add_sub_cancel, Nat.sub_zero] at hmirror
    rw [Nat.mod_eq_of_lt hlt] at hmirror
    simp [hmirror]
  · rw [Bool.or_eq_true]
    left
    simp only [Bool.not_eq_true', Bool.and_eq_false_iff, decide_eq_false_iff_not]
    omega

theorem leafQuickTest_true {n : ℕ} (hp : IsBasePalindrome 10 n) : leafQuickTest n = true := by
  simp [leafQuickTest, lastDigitMatchesLeading_true hp]

/-! ## The search finds the candidate -/

theorem Candidate.mem_visit {n bits : ℕ} (c : Candidate n bits) : ∀ remaining depth,
    depth + (remaining + 1) = (Shape.ofBits bits).depthMax →
      ∀ previous, (0 < depth → previous = n / 16 ^ (depth - 1) % 16) →
      n ∈ (visit (Shape.ofBits bits) (remaining + 1) depth (n % 16 ^ depth)
        (n / 16 ^ ((Shape.ofBits bits).hexLength - depth)) previous).hits := by
  intro remaining
  induction remaining with
  | zero =>
    intro depth hdepth previous hprevious
    rw [visit]
    simp only []
    rw [mem_sum_hits]
    refine ⟨_, List.mem_map.mpr ⟨n / 16 ^ depth % 16, List.mem_range.mpr (Nat.mod_lt _ (by norm_num)), rfl⟩, ?_⟩
    have hviable := c.childViable_true (depth := depth) (by omega) hprevious
    simp only [Shape.ofBits] at hdepth hviable ⊢
    have hd : depth < (bits + 3) / 4 := by omega
    simp only [low_step, c.top_step hd, hviable, ite_true, beq_self_eq_true, leafValue]
    rw [leaf_value_eq n _ _ (by omega), (isTriPalindrome_iff n).mpr c.tri,
      (isPalindromeIn_iff 10 n (by norm_num)).mpr c.tri.2.1, leafQuickTest_true c.tri.2.1]
    simp
  | succ remaining ih =>
    intro depth hdepth previous hprevious
    rw [visit]
    simp only []
    rw [mem_sum_hits]
    refine ⟨_, List.mem_map.mpr ⟨n / 16 ^ depth % 16, List.mem_range.mpr (Nat.mod_lt _ (by norm_num)), rfl⟩, ?_⟩
    have hviable := c.childViable_true (depth := depth) (by omega) hprevious
    have hbelow := ih (depth + 1) (by omega) (n / 16 ^ depth % 16) (fun _ => by rw [Nat.add_sub_cancel])
    simp only [Shape.ofBits] at hdepth hviable hbelow ⊢
    have hd : depth < (bits + 3) / 4 := by omega
    have hprune := c.twoAdicPrune_false (fixed := depth + 1) (by omega)
    simp only [Shape.ofBits] at hprune
    simp only [low_step, c.top_step hd, hviable, ite_true, Nat.add_one_ne_zero, beq_iff_eq, ite_false, hprune,
      Bool.false_eq_true]
    exact hbelow

/-- Completeness of the hit list: every positive tri-palindrome is reported at its bit length. -/
theorem searchBitLength_complete {n : ℕ} (hpos : 0 < n) (h : IsTriPalindrome n) :
    n ∈ (searchBitLength (Nat.digits 2 n).length).hits := by
  have c : Candidate n (Nat.digits 2 n).length := ⟨hpos, rfl, h⟩
  have hb := c.bits_pos
  unfold searchBitLength
  have hmax : 0 < (Shape.ofBits (Nat.digits 2 n).length).depthMax := by
    simp only [Shape.ofBits]
    omega
  obtain ⟨remaining, hr⟩ : ∃ remaining, (Shape.ofBits (Nat.digits 2 n).length).depthMax = remaining + 1 :=
    ⟨_, (Nat.succ_pred_eq_of_pos hmax).symm⟩
  have := c.mem_visit remaining 0 (by omega) 0 (fun h => absurd h (lt_irrefl 0))
  have htop : n / 16 ^ (Shape.ofBits (Nat.digits 2 n).length).hexLength = 0 := Nat.div_eq_of_lt c.upper16
  rw [Nat.sub_zero, htop, pow_zero, Nat.mod_one] at this
  show n ∈ (visit _ (Shape.ofBits (Nat.digits 2 n).length).depthMax 0 0 0 0).hits
  rwa [hr]

/-- If the checker reports no hits for the bit lengths `first .. first + count - 1`, there is no tri-palindrome in
`[2^(first-1), 2^(first+count-1))`. -/
theorem noHitsInBitLengths_sound {first count : ℕ} (hfirst : 0 < first)
    (h : noHitsInBitLengths first count = true) (n : ℕ) (h1 : 2 ^ (first - 1) ≤ n)
    (h2 : n < 2 ^ (first + count - 1)) : ¬ IsTriPalindrome n := by
  intro htri
  have hpos : 0 < n := lt_of_lt_of_le (by positivity) h1
  have hlen1 := (Nat.lt_digits_length_iff (b := 2) (by norm_num) n).mpr h1
  have hlen2 := (Nat.digits_length_le_iff (b := 2) (by norm_num) n).mpr h2
  unfold noHitsInBitLengths at h
  rw [List.all_eq_true] at h
  have hmem := h (Nat.digits 2 n).length (List.mem_range'_1.mpr ⟨by omega, by omega⟩)
  rw [List.isEmpty_iff] at hmem
  have := searchBitLength_complete hpos htri
  rw [hmem] at this
  simp at this

end TriPal
