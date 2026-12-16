import TriPalProofs.LimbRule2

/-!
# The decimal prefix on limbs

The prefix exponent read off decimal limbs equals `commonExponentQuotient` (`commonExponent_eq`), the new prefix
digits read off limbs equal the quotient's digits (`digitAt_eq`), and `extend` adds `10^length * rev(new digits)` to
both residues (`extend_spec`). Together: `childPrefix_rel`, the limb prefix of a child stands for
`childPrefixFast`.
-/

namespace TriPal

/-! ## Decimal limbs -/

theorem decimal_split (exponent : ℕ) : 10 ^ exponent = decimalBase ^ (exponent / 18) * 10 ^ (exponent % 18) := by
  rw [decimalBase_eq, ← pow_mul, ← pow_add, Nat.div_add_mod]

theorem decimal_partial_dvd (exponent : ℕ) : 10 ^ (exponent % 18) ∣ decimalBase := by
  rw [decimalBase_eq]
  exact Nat.pow_dvd_pow 10 (Nat.mod_lt _ (by norm_num)).le

theorem LimbTables.quotientEq_eq (tables : Tables) {x y : L10} (hx : x.Normal decimalBase)
    (hy : y.Normal decimalBase) (exponent : ℕ) :
    (LimbTables.build tables).quotientEq x y exponent =
      decide (x.toNat decimalBase / 10 ^ exponent = y.toNat decimalBase / 10 ^ exponent) := by
  unfold LimbTables.quotientEq
  rw [LimbTables.power10_eq, L10.quotientEq_eq (by positivity) (decimal_partial_dvd exponent) hx hy,
    ← decimal_split]

theorem LimbTables.digitAt_eq (tables : Tables) {x : L10} (hx : x.Normal decimalBase) (position : ℕ) :
    (LimbTables.build tables).digitAt x position = x.toNat decimalBase / 10 ^ position % 10 := by
  unfold LimbTables.digitAt
  rw [LimbTables.power10_eq, L10.get_eq, decimal_split position, L10.toNat,
    L10.listValue_div_split (by positivity) (decimal_partial_dvd position) _ _ hx]
  have h10 : 10 ∣ decimalBase / 10 ^ (position % 18) := by
    rw [decimalBase_eq, Nat.pow_div (Nat.mod_lt _ (by norm_num)).le (by norm_num)]
    exact dvd_pow_self 10 (by omega)
  obtain ⟨c, hc⟩ := h10
  rw [hc, Nat.mul_assoc, Nat.add_mul_mod_self_left]

theorem LimbTables.commonExponent_eq (tables : Tables) (hpower : ∀ exponent, tables.power10 exponent = 10 ^ exponent)
    {low high : L10} (hlow : low.Normal decimalBase) (hhigh : high.Normal decimalBase) : ∀ fuel exponent,
    (LimbTables.build tables).commonExponent low high fuel exponent =
      (tables.commonExponentQuotient (low.toNat decimalBase) (high.toNat decimalBase) fuel exponent).map Prod.fst
  | 0, _ => rfl
  | fuel + 1, exponent => by
    simp only [LimbTables.commonExponent, Tables.commonExponentQuotient, hpower]
    rw [LimbTables.quotientEq_eq tables hlow hhigh, LimbTables.quotientEq_eq tables hlow (L10.normal_zero decimalBase_pos),
      L10.toNat_zero, Nat.zero_div]
    have ih := LimbTables.commonExponent_eq tables hpower hlow hhigh fuel (exponent + 1)
    generalize low.toNat decimalBase / 10 ^ exponent = first at *
    generalize high.toNat decimalBase / 10 ^ exponent = second at *
    by_cases h1 : first = second
    · subst h1
      by_cases h2 : first = 0
      · subst h2
        simp
      · simp [h2]
    · simp [h1, ih]

/-! ## Residues -/

theorem natCast_toNat_add_binary {x y : L10} (hx : x.Normal binaryBase) (hy : y.Normal binaryBase) :
    (((L10.add binaryBase x y).toNat binaryBase : ℕ) : ZMod binaryModulus) =
      x.toNat binaryBase + y.toNat binaryBase := by
  rw [L10.toNat_add hx hy, binaryModulus, ZMod.natCast_mod]
  push_cast
  rfl

theorem natCast_toNat_add_quinary {x y : L10} (hx : x.Normal quinaryBase) (hy : y.Normal quinaryBase) :
    (((L10.add quinaryBase x y).toNat quinaryBase : ℕ) : ZMod quinaryModulus) =
      x.toNat quinaryBase + y.toNat quinaryBase := by
  rw [L10.toNat_add hx hy, quinaryModulus, ZMod.natCast_mod]
  push_cast
  rfl

theorem natCast_ofNat_binary (n : ℕ) :
    (((L10.ofNat binaryBase n).toNat binaryBase : ℕ) : ZMod binaryModulus) = n :=
  L10.natCast_toNat_ofNat binaryBase_pos n

theorem natCast_ofNat_quinary (n : ℕ) :
    (((L10.ofNat quinaryBase n).toNat quinaryBase : ℕ) : ZMod quinaryModulus) = n :=
  L10.natCast_toNat_ofNat quinaryBase_pos n

/-- `modulus - x % modulus` is `-x`. -/
theorem natCast_negate {modulus : ℕ} (hmodulus : 0 < modulus) (x : ℕ) :
    ((modulus - x % modulus : ℕ) : ZMod modulus) = -(x : ZMod modulus) := by
  rw [Nat.cast_sub (Nat.mod_lt x hmodulus).le, ZMod.natCast_self, ZMod.natCast_mod]
  ring

theorem binaryModulus_pos : 0 < binaryModulus := by rw [binaryModulus_eq]; positivity
theorem quinaryModulus_pos : 0 < quinaryModulus := by rw [quinaryModulus_eq]; positivity

theorem residuesOf_spec (reversed value : ℕ) :
    (residuesOf reversed value).1.Normal binaryBase ∧ (residuesOf reversed value).2.Normal quinaryBase ∧
      (((residuesOf reversed value).1.toNat binaryBase : ℕ) : ZMod binaryModulus) =
        (reversed : ZMod binaryModulus) - value ∧
      (((residuesOf reversed value).2.toNat quinaryBase : ℕ) : ZMod quinaryModulus) =
        (reversed : ZMod quinaryModulus) - value := by
  refine ⟨L10.normal_ofNat binaryBase_pos _, L10.normal_ofNat quinaryBase_pos _, ?_, ?_⟩
  · show (((L10.ofNat binaryBase (reversed + (binaryModulus - value % binaryModulus))).toNat binaryBase : ℕ) :
      ZMod binaryModulus) = _
    rw [natCast_ofNat_binary, Nat.cast_add, natCast_negate binaryModulus_pos]
    ring
  · show (((L10.ofNat quinaryBase (reversed + (quinaryModulus - value % quinaryModulus))).toNat quinaryBase : ℕ) :
      ZMod quinaryModulus) = _
    rw [natCast_ofNat_quinary, Nat.cast_add, natCast_negate quinaryModulus_pos]
    ring

theorem LimbTables.extend_spec (tables : Tables) {low : L10} (hlow : low.Normal decimalBase) (length : ℕ) :
    ∀ count (residue2 residue5 : L10) (position : ℕ), residue2.Normal binaryBase → residue5.Normal quinaryBase →
      ((LimbTables.build tables).extend low length residue2 residue5 position count).1.Normal binaryBase ∧
      ((LimbTables.build tables).extend low length residue2 residue5 position count).2.Normal quinaryBase ∧
      ((((LimbTables.build tables).extend low length residue2 residue5 position count).1.toNat binaryBase : ℕ) :
          ZMod binaryModulus) =
        residue2.toNat binaryBase + 10 ^ length * revLoop (low.toNat decimalBase / 10 ^ position) count 0 ∧
      ((((LimbTables.build tables).extend low length residue2 residue5 position count).2.toNat quinaryBase : ℕ) :
          ZMod quinaryModulus) =
        residue5.toNat quinaryBase + 10 ^ length * revLoop (low.toNat decimalBase / 10 ^ position) count 0
  | 0, residue2, residue5, position, h2, h5 => by
    rw [LimbTables.extend]
    refine ⟨h2, h5, ?_, ?_⟩ <;> simp only [revLoop, Nat.cast_zero, mul_zero, add_zero]
  | count + 1, residue2, residue5, position, h2, h5 => by
    have hdigit := LimbTables.digitAt_eq tables hlow position
    have hdigitLt : (LimbTables.build tables).digitAt low position < 10 := by rw [hdigit]; exact Nat.mod_lt _ (by norm_num)
    rw [LimbTables.extend]
    dsimp only
    rw [LimbTables.digitPower2_eq tables _ hdigitLt, LimbTables.digitPower5_eq tables _ hdigitLt]
    have hn2 := L10.normal_add h2 (L10.normal_ofNat (n := (LimbTables.build tables).digitAt low position *
      10 ^ (length + count)) binaryBase_pos)
    have hn5 := L10.normal_add h5 (L10.normal_ofNat (n := (LimbTables.build tables).digitAt low position *
      10 ^ (length + count)) quinaryBase_pos)
    obtain ⟨n2, n5, c2, c5⟩ := LimbTables.extend_spec tables hlow length count _ _ (position + 1) hn2 hn5
    have hrev : revLoop (low.toNat decimalBase / 10 ^ position) (count + 1) 0 =
        (low.toNat decimalBase / 10 ^ position % 10) * 10 ^ count +
          revLoop (low.toNat decimalBase / 10 ^ (position + 1)) count 0 := by
      rw [revLoop, revLoop_accumulator, pow_succ, ← Nat.div_div_eq_div_mul]
      ring
    refine ⟨n2, n5, ?_, ?_⟩
    · rw [c2, natCast_toNat_add_binary h2 (L10.normal_ofNat binaryBase_pos _), natCast_ofNat_binary, hdigit, hrev]
      push_cast
      ring
    · rw [c5, natCast_toNat_add_quinary h5 (L10.normal_ofNat quinaryBase_pos _), natCast_ofNat_quinary, hdigit, hrev]
      push_cast
      ring

/-! ## The decimal prefix of a child -/

theorem LimbTables.fullPrefix_rel (tables : Tables) (exponent : ℕ) (low : L10) :
    PrefixRel (low.toNat decimalBase) (some ((LimbTables.build tables).fullPrefix exponent low))
      (some (TriPal.fullPrefix exponent (low.toNat decimalBase / tables.power10 exponent))) := by
  obtain ⟨n2, n5, c2, c5⟩ := residuesOf_spec
    (TriPal.fullPrefix exponent (low.toNat decimalBase / tables.power10 exponent)).reversed (low.toNat decimalBase)
  exact ⟨rfl, rfl, n2, n5, c2, c5⟩

theorem middleWidth_le (shape : Shape) {fixed : ℕ} (h : 2 * fixed ≤ shape.hexLength) :
    middleWidth shape fixed ≤ 16 ^ shape.hexLength := by
  unfold middleWidth
  have hfactor : 2 ^ (4 - shape.padding) - 1 ≤ 15 := by
    have : 2 ^ (4 - shape.padding) ≤ 2 ^ 4 := Nat.pow_le_pow_right (by norm_num) (by omega)
    omega
  have hquotient : (2 ^ (4 - shape.padding) - 1) * (16 ^ (shape.hexLength - 2 * fixed) - 1) / 15 ≤
      16 ^ (shape.hexLength - 2 * fixed) := by
    apply Nat.div_le_of_le_mul
    calc (2 ^ (4 - shape.padding) - 1) * (16 ^ (shape.hexLength - 2 * fixed) - 1)
        ≤ 15 * (16 ^ (shape.hexLength - 2 * fixed) - 1) := Nat.mul_le_mul_right _ hfactor
      _ ≤ 15 * 16 ^ (shape.hexLength - 2 * fixed) := Nat.mul_le_mul_left _ (Nat.sub_le _ _)
  calc 16 ^ fixed * ((2 ^ (4 - shape.padding) - 1) * (16 ^ (shape.hexLength - 2 * fixed) - 1) / 15)
      ≤ 16 ^ fixed * 16 ^ (shape.hexLength - 2 * fixed) := Nat.mul_le_mul_left _ hquotient
    _ = 16 ^ (fixed + (shape.hexLength - 2 * fixed)) := by rw [pow_add]
    _ ≤ 16 ^ shape.hexLength := Nat.pow_le_pow_right (by norm_num) (by omega)

theorem LimbTables.childPrefix_rel {bits : ℕ} {plan : List PlanLevel} {parentL : Option LPrefix}
    {parent : Option Prefix} {value : ℕ} (hparent : PrefixRel value parentL parent) (depth : ℕ) {digit : ℕ}
    (hdigit : digit < 16) {low : L10} (hlow : low.Normal decimalBase)
    (hlowEq : low.toNat decimalBase = value + digit * pairWeight (Shape.ofBits bits) depth)
    (hbound : value + digit * pairWeight (Shape.ofBits bits) depth + middleWidth (Shape.ofBits bits) (depth + 1) <
      decimalBase ^ 10) :
    PrefixRel (value + digit * pairWeight (Shape.ofBits bits) depth)
      ((LimbTables.build (Tables.build bits plan)).childPrefix parentL depth digit low)
      ((Tables.build bits plan).childPrefixFast parent (depth + 1)
        (value + digit * pairWeight (Shape.ofBits bits) depth)) := by
  have hwidthNormal := L10.normal_ofNat decimalBase_pos (middleWidth (Shape.ofBits bits) (depth + 1))
  have hhighNormal := L10.normal_add hlow hwidthNormal
  have hhigh : (L10.add decimalBase low (L10.ofNat decimalBase (middleWidth (Shape.ofBits bits) (depth + 1)))).toNat
      decimalBase = value + digit * pairWeight (Shape.ofBits bits) depth + middleWidth (Shape.ofBits bits) (depth + 1) := by
    rw [L10.toNat_add hlow hwidthNormal, hlowEq, L10.toNat_ofNat_of_lt decimalBase_pos (by omega),
      Nat.mod_eq_of_lt hbound]
  unfold LimbTables.childPrefix Tables.childPrefixFast
  simp only [LimbTables.build_tables, Tables.build_shape]
  rw [LimbTables.width_eq, Tables.build_shape, LimbTables.commonExponent_eq _ (Tables.power10_eq bits plan) hlow hhighNormal, hhigh,
    hlowEq, Tables.width_eq, Tables.commonExponentQuotient_eq, Option.map_map]
  generalize hchild : value + digit * pairWeight (Shape.ofBits bits) depth = child at *
  generalize (Tables.build bits plan).commonExponent child (child + middleWidth (Shape.ofBits bits) (depth + 1))
    ((Shape.ofBits bits).bits / 3 + 4) ((Tables.build bits plan).widthDigitCount (depth + 1)) = result
  rcases result with _ | exponent
  · trivial
  · simp only [Option.map_some, Function.comp_apply]
    rcases parentL with _ | lp <;> rcases parent with _ | p <;> simp only [PrefixRel] at hparent
    · dsimp only
      rw [← hlowEq]
      exact LimbTables.fullPrefix_rel _ exponent low
    · obtain ⟨hexponent, hlength, h2, h5, c2, c5⟩ := hparent
      dsimp only
      rw [hexponent]
      split_ifs with hle
      · have hstep2 := LimbTables.negStep2_eq (Tables.build bits plan) depth hdigit
        have hstep5 := LimbTables.negStep5_eq (Tables.build bits plan) depth hdigit
        rw [hstep2, hstep5]
        have hn2 := L10.normal_add h2 (L10.normal_ofNat (n := binaryModulus - digit *
          pairWeight (Tables.build bits plan).shape depth % binaryModulus) binaryBase_pos)
        have hn5 := L10.normal_add h5 (L10.normal_ofNat (n := quinaryModulus - digit *
          pairWeight (Tables.build bits plan).shape depth % quinaryModulus) quinaryBase_pos)
        obtain ⟨e2, e5, d2, d5⟩ := LimbTables.extend_spec (Tables.build bits plan) hlow lp.length
          (p.exponent - exponent) _ _ exponent hn2 hn5
        refine ⟨rfl, by rw [hlength], e2, e5, ?_, ?_⟩
        · rw [d2, natCast_toNat_add_binary h2 (L10.normal_ofNat binaryBase_pos _), c2, natCast_ofNat_binary,
            natCast_negate binaryModulus_pos, hlowEq, hlength]
          simp only [Tables.power10_eq, Tables.build_shape]
          rw [← revLoop_mod, ← hchild]
          push_cast
          ring
        · rw [d5, natCast_toNat_add_quinary h5 (L10.normal_ofNat quinaryBase_pos _), c5, natCast_ofNat_quinary,
            natCast_negate quinaryModulus_pos, hlowEq, hlength]
          simp only [Tables.power10_eq, Tables.build_shape]
          rw [← revLoop_mod, ← hchild]
          push_cast
          ring
      · rw [← hlowEq]
        exact LimbTables.fullPrefix_rel _ exponent low

end TriPal
