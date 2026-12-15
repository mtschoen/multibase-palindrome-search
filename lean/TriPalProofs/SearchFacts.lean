import TriPalChecker.Search
import TriPalProofs.TreeSound

/-!
# Facts about checker version 2: tables, decimal reversal, windows

Arithmetic lemmas used by `TriPalProofs.SearchSound`. Nothing here depends on the candidate integer.
-/

namespace TriPal

/-! ## Tables -/

theorem tableOf_getD (f : ℕ → ℕ) (count index : ℕ) : (tableOf f count).getD index (f index) = f index := by
  unfold tableOf
  by_cases h : index < count
  · simp [Array.getD, h]
  · simp [Array.getD, h]

@[simp] theorem Tables.build_shape (bits : ℕ) (plan : List PlanLevel) :
    (Tables.build bits plan).shape = Shape.ofBits bits := rfl

@[simp] theorem Tables.power16_eq (bits : ℕ) (plan : List PlanLevel) (exponent : ℕ) :
    (Tables.build bits plan).power16 exponent = 16 ^ exponent := tableOf_getD _ _ _

@[simp] theorem Tables.power10_eq (bits : ℕ) (plan : List PlanLevel) (exponent : ℕ) :
    (Tables.build bits plan).power10 exponent = 10 ^ exponent := tableOf_getD _ _ _

@[simp] theorem Tables.power2_eq (bits : ℕ) (plan : List PlanLevel) (exponent : ℕ) :
    (Tables.build bits plan).power2 exponent = 2 ^ exponent := tableOf_getD _ _ _

@[simp] theorem Tables.width_eq (bits : ℕ) (plan : List PlanLevel) (fixed : ℕ) :
    (Tables.build bits plan).width fixed = middleWidth (Shape.ofBits bits) fixed := tableOf_getD _ _ _

@[simp] theorem Tables.candidates_eq (bits : ℕ) (plan : List PlanLevel) (depth previous : ℕ) :
    (Tables.build bits plan).candidates depth previous = viableDigits (Shape.ofBits bits) depth previous := by
  unfold Tables.candidates Tables.build
  simp only
  split
  · rename_i row hrow
    simp only [List.getElem?_toArray, List.getElem?_map, Option.map_eq_some_iff] at hrow
    obtain ⟨other, hother, rfl⟩ := hrow
    have : other = depth := by
      obtain ⟨_, h⟩ := List.getElem?_eq_some_iff.mp hother
      simpa using h.symm
    subst this
    by_cases hp : previous < 16
    · simp [Array.getD, hp]
    · simp [Array.getD, hp]
  · rfl

theorem Tables.commonExponent_spec (tables : Tables)
    (hpower : ∀ exponent, tables.power10 exponent = 10 ^ exponent) (low high : ℕ) :
    ∀ fuel exponent result, tables.commonExponent low high fuel exponent = some result →
      low / 10 ^ result = high / 10 ^ result ∧ low / 10 ^ result ≠ 0
  | 0, _, _, h => by simp [Tables.commonExponent] at h
  | fuel + 1, exponent, result, h => by
    simp only [Tables.commonExponent, beq_iff_eq, hpower] at h
    split_ifs at h with h1 h2
    · obtain rfl := Option.some.inj h
      exact ⟨h1, h2⟩
    · exact Tables.commonExponent_spec tables hpower low high fuel (exponent + 1) result h

/-! ## Decimal reversal -/

theorem revLoop_accumulator : ∀ count value accumulator,
    revLoop value count accumulator = accumulator * 10 ^ count + revLoop value count 0
  | 0, value, accumulator => by simp [revLoop]
  | count + 1, value, accumulator => by
    simp only [revLoop]
    rw [revLoop_accumulator count _ (accumulator * 10 + value % 10),
      revLoop_accumulator count _ (0 * 10 + value % 10), pow_succ]
    ring

theorem revLoop_add : ∀ first second value accumulator,
    revLoop value (first + second) accumulator = revLoop (value / 10 ^ first) second (revLoop value first accumulator)
  | 0, second, value, accumulator => by simp [revLoop]
  | first + 1, second, value, accumulator => by
    rw [show first + 1 + second = (first + second) + 1 by omega]
    simp only [revLoop]
    rw [revLoop_add first second, Nat.div_div_eq_div_mul, ← pow_succ']

theorem revLoop_mod : ∀ count value accumulator,
    revLoop value count accumulator = revLoop (value % 10 ^ count) count accumulator
  | 0, value, accumulator => by simp [revLoop]
  | count + 1, value, accumulator => by
    simp only [revLoop]
    rw [pow_succ', Nat.mod_mul_right_mod, Nat.mod_mul_right_div_self, revLoop_mod count (value / 10)]

/-- `revLoop` over all digits is Mathlib's reversed digit value. -/
theorem revLoop_digits (value : ℕ) :
    revLoop value (Nat.digits 10 value).length 0 = Nat.ofDigits 10 (Nat.digits 10 value).reverse := by
  induction value using Nat.strong_induction_on with
  | _ value ih =>
    rcases Nat.eq_zero_or_pos value with h | h
    · subst h
      simp [revLoop]
    · rw [Nat.digits_def' (by norm_num) h, List.length_cons, List.reverse_cons, Nat.ofDigits_append]
      simp only [revLoop, zero_mul, zero_add, Nat.ofDigits_singleton, List.length_reverse]
      rw [revLoop_accumulator, ih _ (Nat.div_lt_self h (by norm_num))]
      ring

theorem countDigits_eq : ∀ fuel value, countDigits fuel value = (digitsWithFuel 10 fuel value).length
  | 0, value => rfl
  | fuel + 1, value => by
    simp only [countDigits, digitsWithFuel]
    split <;> simp [countDigits_eq fuel]

theorem countDigits_log2 (value : ℕ) :
    countDigits (Nat.log2 value + 1) value = (Nat.digits 10 value).length := by
  rw [countDigits_eq, digitsWithFuel_eq 10 (by norm_num) _ value Nat.lt_log2_self]

/-- Extending a reversed prefix by `extra` digits. -/
theorem reversed_extend {value above extra : ℕ} (h : value / 10 ^ extra = above) (hpos : 0 < above) :
    (Nat.digits 10 value).length = (Nat.digits 10 above).length + extra ∧
      revLoop value ((Nat.digits 10 above).length + extra) 0 =
        revLoop above (Nat.digits 10 above).length 0 +
          10 ^ (Nat.digits 10 above).length * revLoop (value % 10 ^ extra) extra 0 := by
  set length := (Nat.digits 10 above).length
  obtain ⟨b1, b2⟩ := digits_length_bounds (b := 10) (len := length) (by norm_num) rfl hpos
  have hlength : 0 < length := by
    by_contra hc
    have : length = 0 := by omega
    rw [this] at b2
    simp at b2
    omega
  constructor
  · apply digits_length_eq_of_bounds (by norm_num) _ _ (by omega)
    · have := (Nat.le_div_iff_mul_le (by positivity)).mp (h ▸ b1 : 10 ^ (length - 1) ≤ value / 10 ^ extra)
      calc 10 ^ (length + extra - 1) = 10 ^ (length - 1) * 10 ^ extra := by rw [← pow_add]; congr 1; omega
        _ ≤ value := this
    · have := (Nat.div_lt_iff_lt_mul (by positivity)).mp (h ▸ b2 : value / 10 ^ extra < 10 ^ length)
      calc value < 10 ^ length * 10 ^ extra := this
        _ = 10 ^ (length + extra) := by rw [← pow_add]
  · rw [Nat.add_comm length extra, revLoop_add, h, revLoop_accumulator, ← revLoop_mod]
    ring

/-! ## Subset sums and windows -/

/-- `value` is the sum of a sub-list of `masks`. -/
inductive SubsetSum : List ℕ → ℕ → Prop
  | nil : SubsetSum [] 0
  | skip {masks value} (mask : ℕ) : SubsetSum masks value → SubsetSum (mask :: masks) value
  | take {masks value} (mask : ℕ) : SubsetSum masks value → SubsetSum (mask :: masks) (mask + value)

theorem SubsetSum.append {first second : List ℕ} {x y : ℕ} (hx : SubsetSum first x) (hy : SubsetSum second y) :
    SubsetSum (first ++ second) (x + y) := by
  induction hx with
  | nil => simpa using hy
  | skip mask _ ih => exact SubsetSum.skip mask ih
  | take mask _ ih =>
    rw [Nat.add_assoc]
    exact SubsetSum.take mask ih

theorem SubsetSum.scale {masks : List ℕ} {value : ℕ} (h : SubsetSum masks value) (factor : ℕ) :
    SubsetSum (masks.map (· * factor)) (value * factor) := by
  induction h with
  | nil => simpa using SubsetSum.nil
  | skip mask _ ih => exact SubsetSum.skip _ ih
  | take mask _ ih =>
    rw [Nat.add_mul]
    exact SubsetSum.take _ ih

/-- Decidable form of `SubsetSum`. -/
def isSubsetSum : List ℕ → ℕ → Bool
  | [], value => value == 0
  | mask :: rest, value => isSubsetSum rest value || (decide (mask ≤ value) && isSubsetSum rest (value - mask))

theorem isSubsetSum_sound : ∀ masks value, isSubsetSum masks value = true → SubsetSum masks value
  | [], value, h => by
    simp [isSubsetSum] at h
    subst h
    exact SubsetSum.nil
  | mask :: rest, value, h => by
    simp only [isSubsetSum, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h
    rcases h with h | ⟨hle, h⟩
    · exact SubsetSum.skip mask (isSubsetSum_sound rest value h)
    · have := SubsetSum.take mask (isSubsetSum_sound rest (value - mask) h)
      rwa [Nat.add_sub_cancel' hle] at this

/-- The window bound: every subset sum `y` of the masks has `(lambda * y + shift) mod Q <= bound`. -/
theorem windowStats_bound {modulus lambda : ℕ} (hmodulus : 0 < modulus) {masks : List ℕ} {value : ℕ}
    (h : SubsetSum masks value) :
    (lambda * value + (windowStats modulus lambda masks).1) % modulus ≤ (windowStats modulus lambda masks).2 := by
  suffices key : ∃ x ≤ (windowStats modulus lambda masks).2,
      (lambda * value + (windowStats modulus lambda masks).1) % modulus = x % modulus by
    obtain ⟨x, hx, heq⟩ := key
    rw [heq]
    exact le_trans (Nat.mod_le _ _) hx
  induction h with
  | nil => exact ⟨0, by simp [windowStats], by simp [windowStats]⟩
  | @skip masks value mask _ ih =>
    obtain ⟨x, hx, heq⟩ := ih
    have hr := Nat.mod_lt (lambda * mask) hmodulus
    simp only [windowStats]
    split_ifs
    · exact ⟨x, by omega, heq⟩
    · refine ⟨x + (modulus - lambda * mask % modulus), by omega, ?_⟩
      rw [← Nat.add_assoc, Nat.add_mod, heq, ← Nat.add_mod]
  | @take masks value mask _ ih =>
    obtain ⟨x, hx, heq⟩ := ih
    have hr := Nat.mod_lt (lambda * mask) hmodulus
    simp only [windowStats]
    split_ifs
    · refine ⟨lambda * mask % modulus + x, by omega, ?_⟩
      rw [Nat.mul_add, Nat.add_assoc, Nat.add_mod, heq]
      exact Nat.add_mod_mod _ _ _
    · refine ⟨x, by omega, ?_⟩
      have : lambda * (mask + value) + ((windowStats modulus lambda masks).1 + (modulus - lambda * mask % modulus)) =
          (lambda * value + (windowStats modulus lambda masks).1) +
            (lambda * mask + (modulus - lambda * mask % modulus)) := by ring
      have hzero : (lambda * mask + (modulus - lambda * mask % modulus)) % modulus = 0 := by
        have hsplit := Nat.mod_add_div (lambda * mask) modulus
        have e : lambda * mask + (modulus - lambda * mask % modulus) =
            modulus * (lambda * mask / modulus + 1) := by
          rw [Nat.mul_add, Nat.mul_one]
          omega
        rw [e, Nat.mul_mod_right]
      rw [this, Nat.add_mod, heq, hzero, Nat.add_zero, Nat.mod_mod]

/-- If `(low + y) = R (mod Q)`, then `y mod Q` is the checker's target `(R mod Q + Q - low mod Q) mod Q`. -/
theorem target_eq {modulus low value reversed : ℕ} (hmodulus : 0 < modulus)
    (h : (low + value) % modulus = reversed % modulus) :
    value % modulus = (reversed % modulus + modulus - low % modulus) % modulus := by
  have ha := Nat.mod_lt low hmodulus
  have hc := Nat.mod_lt value hmodulus
  rw [Nat.add_mod] at h
  have hsum := Nat.mod_add_div (low % modulus + value % modulus) modulus
  have hquot : (low % modulus + value % modulus) / modulus < 2 :=
    (Nat.div_lt_iff_lt_mul hmodulus).mpr (by omega)
  interval_cases hq : (low % modulus + value % modulus) / modulus
  · rw [h] at hsum
    rw [show reversed % modulus + modulus - low % modulus = value % modulus + modulus by omega,
      Nat.add_mod_right, Nat.mod_mod]
  · rw [h] at hsum
    rw [show reversed % modulus + modulus - low % modulus = value % modulus by omega, Nat.mod_mod]

end TriPal
