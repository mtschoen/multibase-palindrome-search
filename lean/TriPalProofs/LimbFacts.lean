import Mathlib.Data.ZMod.Basic
import Mathlib.Tactic.Ring
import Mathlib.Tactic.Positivity
import Mathlib.Tactic.Linarith
import Mathlib.Tactic.Tauto
import TriPalChecker.Limbs

/-!
# The limb operations agree with `Nat` arithmetic

Each straight-line operation of `TriPalChecker.Limbs` is first shown equal to a recursive list function (by
unfolding), and the list function is proved by induction. "Normal" means every limb is below the base.
-/

namespace TriPal
namespace L10

/-- Every limb is below `base`. -/
def Normal (base : ℕ) (x : L10) : Prop := ∀ v ∈ x.toList, v < base

@[simp] theorem toList_length (x : L10) : x.toList.length = 10 := rfl

/-! ## One helper -/

theorem add_mul_mod_mul {low base t m : ℕ} (hlow : low < base) (hm : 0 < m) :
    (low + base * t) % (base * m) = low + base * (t % m) := by
  have hsplit : low + base * t = (low + base * (t % m)) + base * m * (t / m) := by
    conv_lhs => rw [← Nat.mod_add_div t m]
    ring
  have hlt : low + base * (t % m) < base * m := by
    have h1 := Nat.mod_lt t hm
    have : base * (t % m) + base ≤ base * m := by
      calc base * (t % m) + base = base * (t % m + 1) := by ring
        _ ≤ base * m := Nat.mul_le_mul_left _ h1
    omega
  rw [hsplit, Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt hlt]

/-! ## Values of limb lists -/

theorem listValue_lt {base : ℕ} : ∀ {xs : List ℕ}, (∀ v ∈ xs, v < base) → listValue base xs < base ^ xs.length
  | [], _ => by simp [listValue]
  | x :: xs, h => by
    have hx := h x (by simp)
    have ih := listValue_lt (xs := xs) (fun v hv => h v (by simp [hv]))
    simp only [listValue, List.length_cons, pow_succ']
    have : base * listValue base xs + base ≤ base * base ^ xs.length := by
      calc base * listValue base xs + base = base * (listValue base xs + 1) := by ring
        _ ≤ base * base ^ xs.length := Nat.mul_le_mul_left _ ih
    omega

theorem toNat_lt {base : ℕ} {x : L10} (h : x.Normal base) : x.toNat base < base ^ 10 := listValue_lt h

theorem listValue_injective {base : ℕ} : ∀ {xs ys : List ℕ}, xs.length = ys.length →
    (∀ v ∈ xs, v < base) → (∀ v ∈ ys, v < base) → listValue base xs = listValue base ys → xs = ys
  | [], [], _, _, _, _ => rfl
  | x :: xs, y :: ys, hlen, hx, hy, h => by
    simp only [listValue] at h
    have hx0 := hx x (by simp)
    have hy0 := hy y (by simp)
    have hbase : 0 < base := by omega
    have h1 : x = y := by
      have := congrArg (· % base) h
      simp only [Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt hx0, Nat.mod_eq_of_lt hy0] at this
      exact this
    subst h1
    have h2 : listValue base xs = listValue base ys := by
      have := Nat.eq_of_mul_eq_mul_left hbase (Nat.add_left_cancel h)
      exact this
    rw [listValue_injective (by simpa using hlen) (fun v hv => hx v (by simp [hv]))
      (fun v hv => hy v (by simp [hv])) h2]
  | [], _ :: _, hlen, _, _, _ => by simp at hlen
  | _ :: _, [], hlen, _, _, _ => by simp at hlen

/-! ## `ofNat` -/

def ofNatList (base n : ℕ) : ℕ → List ℕ
  | 0 => []
  | count + 1 => n % base :: ofNatList base (n / base) count

theorem ofNatList_spec {base : ℕ} (hbase : 0 < base) : ∀ count n,
    listValue base (ofNatList base n count) = n % base ^ count ∧ ∀ v ∈ ofNatList base n count, v < base
  | 0, n => by simp [ofNatList, listValue, Nat.mod_one]
  | count + 1, n => by
    obtain ⟨ih1, ih2⟩ := ofNatList_spec hbase count (n / base)
    refine ⟨?_, ?_⟩
    · simp only [ofNatList, listValue, ih1, pow_succ']
      rw [← add_mul_mod_mul (Nat.mod_lt n hbase) (by positivity), Nat.mod_add_div]
    · intro v hv
      simp only [ofNatList, List.mem_cons] at hv
      rcases hv with rfl | hv
      · exact Nat.mod_lt _ hbase
      · exact ih2 v hv

theorem ofNat_toList (base n : ℕ) : (ofNat base n).toList = ofNatList base n 10 := rfl

theorem toNat_ofNat {base : ℕ} (hbase : 0 < base) (n : ℕ) : (ofNat base n).toNat base = n % base ^ 10 := by
  unfold toNat
  rw [ofNat_toList]
  exact (ofNatList_spec hbase 10 n).1

theorem normal_ofNat {base : ℕ} (hbase : 0 < base) (n : ℕ) : (ofNat base n).Normal base := by
  intro v hv
  rw [ofNat_toList] at hv
  exact (ofNatList_spec hbase 10 n).2 v hv

theorem normal_zero {base : ℕ} (hbase : 0 < base) : zero.Normal base := by
  intro v hv
  simp [zero, toList] at hv
  omega

@[simp] theorem toNat_zero (base : ℕ) : zero.toNat base = 0 := by
  simp [zero, toNat, toList, listValue]

/-! ## Addition -/

def addList (base : ℕ) : List ℕ → List ℕ → ℕ → List ℕ
  | x :: xs, y :: ys, carry =>
    let sum := x + y + carry
    sumLimb base sum :: addList base xs ys (sumCarry base sum)
  | _, _, _ => []

theorem add_toList (base : ℕ) (x y : L10) : (add base x y).toList = addList base x.toList y.toList 0 := rfl

theorem addList_spec {base : ℕ} : ∀ {xs ys : List ℕ} {carry : ℕ}, xs.length = ys.length →
    (∀ v ∈ xs, v < base) → (∀ v ∈ ys, v < base) → carry ≤ 1 →
    listValue base (addList base xs ys carry) = (listValue base xs + listValue base ys + carry) % base ^ xs.length ∧
      ∀ v ∈ addList base xs ys carry, v < base
  | [], [], carry, _, _, _, _ => by simp [addList, listValue, Nat.mod_one]
  | x :: xs, y :: ys, carry, hlen, hx, hy, hcarry => by
    have hx0 := hx x (by simp)
    have hy0 := hy y (by simp)
    have hsum : x + y + carry < 2 * base := by omega
    have hcarry' : sumCarry base (x + y + carry) ≤ 1 := by unfold sumCarry; split_ifs <;> omega
    have hlimb : sumLimb base (x + y + carry) < base := by unfold sumLimb; split_ifs <;> omega
    have hsplit : x + y + carry = sumLimb base (x + y + carry) + base * sumCarry base (x + y + carry) := by
      unfold sumLimb sumCarry; split_ifs <;> omega
    obtain ⟨ih1, ih2⟩ := addList_spec (xs := xs) (ys := ys) (carry := sumCarry base (x + y + carry))
      (by simpa using hlen) (fun v hv => hx v (by simp [hv])) (fun v hv => hy v (by simp [hv])) hcarry'
    refine ⟨?_, ?_⟩
    · simp only [addList, listValue, ih1, List.length_cons, pow_succ']
      rw [← add_mul_mod_mul hlimb (pow_pos (by omega) _)]
      congr 1
      have := hsplit
      nlinarith
    · intro v hv
      simp only [addList, List.mem_cons] at hv
      rcases hv with rfl | hv
      · exact hlimb
      · exact ih2 v hv
  | [], _ :: _, _, hlen, _, _, _ => by simp at hlen
  | _ :: _, [], _, hlen, _, _, _ => by simp at hlen

theorem toNat_add {base : ℕ} {x y : L10} (hx : x.Normal base) (hy : y.Normal base) :
    (add base x y).toNat base = (x.toNat base + y.toNat base) % base ^ 10 := by
  unfold toNat
  rw [add_toList, (addList_spec (xs := x.toList) (ys := y.toList) rfl hx hy (Nat.zero_le 1)).1]
  simp

theorem normal_add {base : ℕ} {x y : L10} (hx : x.Normal base) (hy : y.Normal base) : (add base x y).Normal base := by
  intro v hv
  rw [add_toList] at hv
  exact (addList_spec (xs := x.toList) (ys := y.toList) rfl hx hy (Nat.zero_le 1)).2 v hv

/-! ## Multiplication -/

def normList (base : ℕ) : List ℕ → ℕ → List ℕ
  | c :: cs, carry => (c + carry) % base :: normList base cs ((c + carry) / base)
  | [], _ => []

theorem normalize_toList (base : ℕ) (c : L10) : (normalize base c).toList = normList base c.toList 0 := rfl

theorem normList_spec {base : ℕ} (hbase : 0 < base) : ∀ (cs : List ℕ) (carry : ℕ),
    listValue base (normList base cs carry) = (listValue base cs + carry) % base ^ cs.length ∧
      ∀ v ∈ normList base cs carry, v < base
  | [], carry => by simp [normList, listValue, Nat.mod_one]
  | c :: cs, carry => by
    obtain ⟨ih1, ih2⟩ := normList_spec hbase cs ((c + carry) / base)
    refine ⟨?_, ?_⟩
    · simp only [normList, listValue, ih1, List.length_cons, pow_succ']
      rw [← add_mul_mod_mul (Nat.mod_lt _ hbase) (by positivity)]
      congr 1
      have := Nat.mod_add_div (c + carry) base
      nlinarith
    · intro v hv
      simp only [normList, List.mem_cons] at hv
      rcases hv with rfl | hv
      · exact Nat.mod_lt _ hbase
      · exact ih2 v hv

theorem convolve_spec (base : ℕ) (a b : L10) :
    (convolve a b).toNat base % base ^ 10 = (a.toNat base * b.toNat base) % base ^ 10 := by
  obtain ⟨a0, a1, a2, a3, a4, a5, a6, a7, a8, a9⟩ := a
  obtain ⟨b0, b1, b2, b3, b4, b5, b6, b7, b8, b9⟩ := b
  simp only [convolve, toNat, toList, listValue]
  have key : (a0 + base * (a1 + base * (a2 + base * (a3 + base * (a4 + base * (a5 + base * (a6 + base * (a7 +
      base * (a8 + base * (a9 + base * 0)))))))))) *
      (b0 + base * (b1 + base * (b2 + base * (b3 + base * (b4 + base * (b5 + base * (b6 + base * (b7 +
      base * (b8 + base * (b9 + base * 0)))))))))) =
      (a0 * b0 + base * (a0 * b1 + a1 * b0 + base * (a0 * b2 + a1 * b1 + a2 * b0 + base * (a0 * b3 + a1 * b2 +
      a2 * b1 + a3 * b0 + base * (a0 * b4 + a1 * b3 + a2 * b2 + a3 * b1 + a4 * b0 + base * (a0 * b5 + a1 * b4 +
      a2 * b3 + a3 * b2 + a4 * b1 + a5 * b0 + base * (a0 * b6 + a1 * b5 + a2 * b4 + a3 * b3 + a4 * b2 +
      a5 * b1 + a6 * b0 + base * (a0 * b7 + a1 * b6 + a2 * b5 + a3 * b4 + a4 * b3 + a5 * b2 + a6 * b1 +
      a7 * b0 + base * (a0 * b8 + a1 * b7 + a2 * b6 + a3 * b5 + a4 * b4 + a5 * b3 + a6 * b2 + a7 * b1 +
      a8 * b0 + base * (a0 * b9 + a1 * b8 + a2 * b7 + a3 * b6 + a4 * b5 + a5 * b4 + a6 * b3 + a7 * b2 +
      a8 * b1 + a9 * b0 + base * 0)))))))))) +
      base ^ 10 * (a1 * b9 * base ^ 0 + a2 * b8 * base ^ 0 + a2 * b9 * base ^ 1 + a3 * b7 * base ^ 0 +
      a3 * b8 * base ^ 1 + a3 * b9 * base ^ 2 + a4 * b6 * base ^ 0 + a4 * b7 * base ^ 1 + a4 * b8 * base ^ 2 +
      a4 * b9 * base ^ 3 + a5 * b5 * base ^ 0 + a5 * b6 * base ^ 1 + a5 * b7 * base ^ 2 + a5 * b8 * base ^ 3 +
      a5 * b9 * base ^ 4 + a6 * b4 * base ^ 0 + a6 * b5 * base ^ 1 + a6 * b6 * base ^ 2 + a6 * b7 * base ^ 3 +
      a6 * b8 * base ^ 4 + a6 * b9 * base ^ 5 + a7 * b3 * base ^ 0 + a7 * b4 * base ^ 1 + a7 * b5 * base ^ 2 +
      a7 * b6 * base ^ 3 + a7 * b7 * base ^ 4 + a7 * b8 * base ^ 5 + a7 * b9 * base ^ 6 + a8 * b2 * base ^ 0 +
      a8 * b3 * base ^ 1 + a8 * b4 * base ^ 2 + a8 * b5 * base ^ 3 + a8 * b6 * base ^ 4 + a8 * b7 * base ^ 5 +
      a8 * b8 * base ^ 6 + a8 * b9 * base ^ 7 + a9 * b1 * base ^ 0 + a9 * b2 * base ^ 1 + a9 * b3 * base ^ 2 +
      a9 * b4 * base ^ 3 + a9 * b5 * base ^ 4 + a9 * b6 * base ^ 5 + a9 * b7 * base ^ 6 + a9 * b8 * base ^ 7 +
      a9 * b9 * base ^ 8) := by ring
  rw [key, Nat.add_mul_mod_self_left]

theorem toNat_mul {base : ℕ} (hbase : 0 < base) (a b : L10) :
    (mul base a b).toNat base = (a.toNat base * b.toNat base) % base ^ 10 := by
  unfold mul
  have h := (normList_spec hbase (convolve a b).toList 0).1
  rw [← normalize_toList] at h
  rw [show (normalize base (convolve a b)).toNat base = _ from h]
  simp only [Nat.add_zero, toList_length]
  exact convolve_spec base a b

theorem normal_mul {base : ℕ} (hbase : 0 < base) (a b : L10) : (mul base a b).Normal base := by
  intro v hv
  unfold mul at hv
  rw [normalize_toList] at hv
  exact (normList_spec hbase _ 0).2 v hv

/-! ## Truncation -/

def truncList : List ℕ → ℕ → ℕ → List ℕ
  | [], _, _ => []
  | x :: xs, 0, p => x % p :: xs.map fun _ => 0
  | x :: xs, k + 1, p => x :: truncList xs k p

theorem truncate_toList (x : L10) (k p : ℕ) : (truncate x k p).toList = truncList x.toList k p := by
  obtain ⟨x0, x1, x2, x3, x4, x5, x6, x7, x8, x9⟩ := x
  rcases k with _ | _ | _ | _ | _ | _ | _ | _ | _ | _ | k <;> rfl

theorem listValue_zeros (base : ℕ) : ∀ xs : List ℕ, listValue base (xs.map fun _ => 0) = 0
  | [] => rfl
  | _ :: xs => by
    show 0 + base * listValue base (xs.map fun _ => 0) = 0
    rw [listValue_zeros base xs]
    simp

theorem truncList_spec {base p : ℕ} (hp : 0 < p) (hdvd : p ∣ base) : ∀ (xs : List ℕ) (k : ℕ),
    (∀ v ∈ xs, v < base) → listValue base (truncList xs k p) = listValue base xs % (base ^ k * p)
  | [], k, _ => by simp [truncList, listValue]
  | x :: xs, 0, _ => by
    simp only [truncList, listValue, listValue_zeros, pow_zero, one_mul, Nat.mul_zero, Nat.add_zero]
    obtain ⟨c, rfl⟩ := hdvd
    rw [Nat.mul_assoc, Nat.add_mul_mod_self_left]
  | x :: xs, k + 1, h => by
    have hx := h x (by simp)
    simp only [truncList, listValue]
    rw [truncList_spec hp hdvd xs k (fun v hv => h v (by simp [hv])), pow_succ', Nat.mul_assoc,
      add_mul_mod_mul hx (Nat.mul_pos (pow_pos (by omega) _) hp)]

theorem toNat_truncate {base p : ℕ} (hp : 0 < p) (hdvd : p ∣ base) {x : L10} (hx : x.Normal base) (k : ℕ) :
    (truncate x k p).toNat base = x.toNat base % (base ^ k * p) := by
  unfold toNat
  rw [truncate_toList]
  exact truncList_spec hp hdvd _ k hx

theorem truncList_lt {base p : ℕ} (hp : p ≤ base) : ∀ (xs : List ℕ) (k : ℕ), (∀ v ∈ xs, v < base) →
    ∀ v ∈ truncList xs k p, v < base
  | [], _, _ => by simp [truncList]
  | x :: xs, 0, h => by
    intro v hv
    simp only [truncList, List.mem_cons, List.mem_map] at hv
    have hx := h x (by simp)
    rcases hv with rfl | ⟨_, _, rfl⟩
    · rcases Nat.eq_zero_or_pos p with h0 | h0
      · subst h0
        rw [Nat.mod_zero]
        exact hx
      · exact lt_of_lt_of_le (Nat.mod_lt x h0) hp
    · omega
  | x :: xs, k + 1, h => by
    intro v hv
    simp only [truncList, List.mem_cons] at hv
    rcases hv with rfl | hv
    · exact h v (by simp)
    · exact truncList_lt hp xs k (fun v hv => h v (by simp [hv])) v hv

theorem normal_truncate {base p : ℕ} (hp : p ≤ base) {x : L10} (hx : x.Normal base) (k : ℕ) :
    (truncate x k p).Normal base := by
  intro v hv
  rw [truncate_toList] at hv
  exact truncList_lt hp _ k hx v hv

/-! ## Zero test and comparison -/

theorem isZero_eq {base : ℕ} (hbase : 0 < base) (x : L10) : x.isZero = decide (x.toNat base = 0) := by
  obtain ⟨x0, x1, x2, x3, x4, x5, x6, x7, x8, x9⟩ := x
  simp only [isZero, toNat, toList, listValue]
  apply Bool.eq_iff_iff.mpr
  simp only [Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq, Nat.add_eq_zero_iff, mul_eq_zero,
    Nat.pos_iff_ne_zero.mp hbase, false_or, Nat.mul_zero, and_true]
  tauto

/-- Big-endian value. -/
def valueBE (base : ℕ) : List ℕ → ℕ
  | [] => 0
  | x :: xs => x * base ^ xs.length + valueBE base xs

theorem valueBE_append (base a : ℕ) : ∀ xs : List ℕ, valueBE base (xs ++ [a]) = base * valueBE base xs + a
  | [] => by simp [valueBE]
  | x :: xs => by
    simp only [List.cons_append, valueBE, valueBE_append base a xs, List.length_append, List.length_singleton,
      pow_succ]
    ring

theorem listValue_eq_valueBE (base : ℕ) : ∀ xs : List ℕ, listValue base xs = valueBE base xs.reverse
  | [] => rfl
  | x :: xs => by
    rw [List.reverse_cons, valueBE_append, ← listValue_eq_valueBE base xs, listValue]
    ring

theorem valueBE_lt {base : ℕ} : ∀ {xs : List ℕ}, (∀ v ∈ xs, v < base) → valueBE base xs < base ^ xs.length := by
  intro xs h
  have := listValue_lt (base := base) (xs := xs.reverse) (fun v hv => h v (List.mem_reverse.mp hv))
  rwa [listValue_eq_valueBE, List.reverse_reverse, List.length_reverse] at this

def ltBE : List ℕ → List ℕ → Bool
  | x :: xs, y :: ys => if x != y then decide (x < y) else ltBE xs ys
  | _, _ => false

theorem ltBE_spec {base : ℕ} : ∀ {xs ys : List ℕ}, xs.length = ys.length → (∀ v ∈ xs, v < base) →
    (∀ v ∈ ys, v < base) → ltBE xs ys = decide (valueBE base xs < valueBE base ys)
  | [], [], _, _, _ => by simp [ltBE, valueBE]
  | x :: xs, y :: ys, hlen, hx, hy => by
    have hlen' : xs.length = ys.length := by simpa using hlen
    have hxs := valueBE_lt (base := base) (xs := xs) (fun v hv => hx v (by simp [hv]))
    have hys := valueBE_lt (base := base) (xs := ys) (fun v hv => hy v (by simp [hv]))
    rw [← hlen'] at hys
    simp only [ltBE, valueBE, hlen']
    by_cases hxy : x = y
    · subst hxy
      simp only [bne_self_eq_false, Bool.false_eq_true, ite_false]
      rw [ltBE_spec hlen' (fun v hv => hx v (by simp [hv])) (fun v hv => hy v (by simp [hv]))]
      simp [← hlen']
    · have hne : (x != y) = true := by simpa using hxy
      simp only [hne, ite_true]
      apply Bool.eq_iff_iff.mpr
      simp only [decide_eq_true_eq]
      rw [← hlen']
      rcases Nat.lt_or_gt_of_ne hxy with h | h
      · constructor
        · intro _
          have : (x + 1) * base ^ xs.length ≤ y * base ^ xs.length := Nat.mul_le_mul_right _ h
          nlinarith
        · intro _; exact h
      · constructor
        · intro h'; omega
        · intro h'
          have : (y + 1) * base ^ xs.length ≤ x * base ^ xs.length := Nat.mul_le_mul_right _ h
          nlinarith
  | [], _ :: _, hlen, _, _ => by simp at hlen
  | _ :: _, [], hlen, _, _ => by simp at hlen

theorem lt_eq {base : ℕ} {x y : L10} (hx : x.Normal base) (hy : y.Normal base) :
    x.lt y = decide (x.toNat base < y.toNat base) := by
  have h := ltBE_spec (base := base) (xs := x.toList.reverse) (ys := y.toList.reverse) (by simp)
    (fun v hv => hx v (List.mem_reverse.mp hv)) (fun v hv => hy v (List.mem_reverse.mp hv))
  unfold toNat
  rw [listValue_eq_valueBE, listValue_eq_valueBE, ← h]
  obtain ⟨x0, x1, x2, x3, x4, x5, x6, x7, x8, x9⟩ := x
  obtain ⟨y0, y1, y2, y3, y4, y5, y6, y7, y8, y9⟩ := y
  rfl

/-! ## Limbs, quotients and digits -/

theorem get_eq (x : L10) (index : ℕ) : x.get index = x.toList.getD index 0 := by
  obtain ⟨x0, x1, x2, x3, x4, x5, x6, x7, x8, x9⟩ := x
  rcases index with _ | _ | _ | _ | _ | _ | _ | _ | _ | _ | index <;> simp [get, toList]

theorem listValue_div_pow {base : ℕ} : ∀ (xs : List ℕ) (k : ℕ), (∀ v ∈ xs, v < base) →
    listValue base xs / base ^ k = listValue base (xs.drop k)
  | xs, 0, _ => by simp
  | [], k + 1, _ => by simp [listValue]
  | x :: xs, k + 1, h => by
    have hx := h x (by simp)
    have hbase : 0 < base := by omega
    simp only [listValue, List.drop_succ_cons]
    rw [pow_succ', ← Nat.div_div_eq_div_mul,
      show (x + base * listValue base xs) / base = listValue base xs by
        rw [Nat.add_mul_div_left _ _ hbase, Nat.div_eq_of_lt hx, Nat.zero_add]]
    exact listValue_div_pow xs k (fun v hv => h v (by simp [hv]))

theorem listValue_drop_cons (base : ℕ) (xs : List ℕ) (k : ℕ) :
    listValue base (xs.drop k) = xs.getD k 0 + base * listValue base (xs.drop (k + 1)) := by
  induction xs generalizing k with
  | nil => simp [listValue]
  | cons x xs ih =>
    rcases k with _ | k
    · simp [listValue]
    · simp only [List.drop_succ_cons, List.getD_cons_succ]
      exact ih k

/-- Dividing a value by `base^k * p` (`p ∣ base`): limb `k` divided by `p`, plus `base / p` times the value above. -/
theorem listValue_div_split {base p : ℕ} (hp : 0 < p) (hdvd : p ∣ base) (xs : List ℕ) (k : ℕ)
    (h : ∀ v ∈ xs, v < base) :
    listValue base xs / (base ^ k * p) =
      xs.getD k 0 / p + base / p * listValue base (xs.drop (k + 1)) := by
  rw [← Nat.div_div_eq_div_mul, listValue_div_pow xs k h, listValue_drop_cons]
  obtain ⟨c, rfl⟩ := hdvd
  rw [show p * c * listValue (p * c) (xs.drop (k + 1)) = p * (c * listValue (p * c) (xs.drop (k + 1))) by ring,
    Nat.add_mul_div_left _ _ hp, Nat.mul_div_cancel_left _ hp]

theorem getD_lt {base : ℕ} : ∀ {xs : List ℕ}, (∀ v ∈ xs, v < base) → 0 < base → ∀ k, xs.getD k 0 < base
  | [], _, hbase, k => by simpa using hbase
  | x :: xs, h, hbase, 0 => by simpa using h x (by simp)
  | x :: xs, h, hbase, k + 1 => by
    simp only [List.getD_cons_succ]
    exact getD_lt (fun v hv => h v (by simp [hv])) hbase k

theorem quotientEq_toList (x y : L10) (k p : ℕ) :
    x.quotientEq y k p =
      (x.toList.getD k 0 / p == y.toList.getD k 0 / p && x.toList.drop (k + 1) == y.toList.drop (k + 1)) := by
  obtain ⟨x0, x1, x2, x3, x4, x5, x6, x7, x8, x9⟩ := x
  obtain ⟨y0, y1, y2, y3, y4, y5, y6, y7, y8, y9⟩ := y
  rcases k with _ | _ | _ | _ | _ | _ | _ | _ | _ | _ | k <;>
    simp [quotientEq, toList, Bool.and_assoc, Nat.zero_div]

theorem quotientEq_eq {base p : ℕ} (hp : 0 < p) (hdvd : p ∣ base) {x y : L10} (hx : x.Normal base)
    (hy : y.Normal base) (k : ℕ) :
    x.quotientEq y k p = decide (x.toNat base / (base ^ k * p) = y.toNat base / (base ^ k * p)) := by
  have hbase : 0 < base := by
    have := hx x.x0 (by simp [toList])
    omega
  unfold toNat
  rw [quotientEq_toList, listValue_div_split hp hdvd _ k hx, listValue_div_split hp hdvd _ k hy]
  have hxk : x.toList.getD k 0 / p < base / p :=
    Nat.div_lt_div_of_lt_of_dvd hdvd (getD_lt hx hbase k)
  have hyk : y.toList.getD k 0 / p < base / p :=
    Nat.div_lt_div_of_lt_of_dvd hdvd (getD_lt hy hbase k)
  have hscale : 0 < base / p := Nat.lt_of_le_of_lt (Nat.zero_le _) hxk
  apply Bool.eq_iff_iff.mpr
  simp only [Bool.and_eq_true, decide_eq_true_eq, beq_iff_eq]
  constructor
  · rintro ⟨h1, h2⟩
    rw [h1, h2]
  · intro h
    have h1 := congrArg (· % (base / p)) h
    simp only [Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt hxk, Nat.mod_eq_of_lt hyk] at h1
    refine ⟨h1, ?_⟩
    rw [h1] at h
    have h2 := Nat.eq_of_mul_eq_mul_left hscale (Nat.add_left_cancel h)
    exact listValue_injective (by simp) (fun v hv => hx v (List.mem_of_mem_drop hv))
      (fun v hv => hy v (List.mem_of_mem_drop hv)) h2

end L10
end TriPal
