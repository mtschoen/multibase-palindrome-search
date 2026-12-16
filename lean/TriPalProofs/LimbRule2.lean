import TriPalProofs.LimbFacts
import TriPalProofs.FastEquality
import TriPalChecker.LimbSearch

/-!
# Limb tables and Rule 2 on limbs

The table lookups of `LimbTables.build` return the intended values, and `rule2Limbs` on the limb Rule 2 base equals
`rule2Fast` on the `Nat` base whenever the quinary residue is `(R - V) mod 5^120` (`rule2Limbs_eq`).
-/

namespace TriPal

/-! ## Constants -/

theorem decimalBase_eq : decimalBase = 10 ^ 18 := by norm_num [decimalBase]
theorem binaryBase_eq : binaryBase = 2 ^ 57 := by norm_num [binaryBase]
theorem quinaryBase_eq : quinaryBase = 5 ^ 12 := by norm_num [quinaryBase]
theorem binaryModulus_eq : binaryModulus = 2 ^ 570 := by rw [binaryModulus, binaryBase_eq, ← pow_mul]
theorem quinaryModulus_eq : quinaryModulus = 5 ^ 120 := by rw [quinaryModulus, quinaryBase_eq, ← pow_mul]

theorem decimalBase_pos : 0 < decimalBase := by norm_num [decimalBase]
theorem binaryBase_pos : 0 < binaryBase := by norm_num [binaryBase]
theorem quinaryBase_pos : 0 < quinaryBase := by norm_num [quinaryBase]

/-! ## Generic helpers -/

theorem eq_of_natCast_eq {modulus a b : ℕ} (ha : a < modulus) (hb : b < modulus)
    (h : (a : ZMod modulus) = b) : a = b := by
  have := (ZMod.natCast_eq_natCast_iff' a b modulus).mp h
  rwa [Nat.mod_eq_of_lt ha, Nat.mod_eq_of_lt hb] at this

theorem natCast_mod_of_dvd {small large : ℕ} (h : small ∣ large) (x : ℕ) :
    ((x % large : ℕ) : ZMod small) = x := by
  rw [← ZMod.natCast_mod (x % large) small, Nat.mod_mod_of_dvd _ h, ZMod.natCast_mod]

namespace L10

theorem toNat_ofNat_of_lt {base n : ℕ} (hbase : 0 < base) (h : n < base ^ 10) : (ofNat base n).toNat base = n := by
  rw [toNat_ofNat hbase, Nat.mod_eq_of_lt h]

theorem natCast_toNat_ofNat {base : ℕ} (hbase : 0 < base) (n : ℕ) :
    ((ofNat base n).toNat base : ZMod (base ^ 10)) = n := by
  rw [toNat_ofNat hbase, ZMod.natCast_mod]

end L10

/-! ## Tables -/

theorem limbLookup_limbTable (f g : ℕ → L10) (count index : ℕ) :
    limbLookup (limbTable f count) index g = if index < count then f index else g index := by
  unfold limbLookup limbTable
  simp only
  split_ifs with h
  · simp [Array.getD, h]
  · rfl

theorem limbLookup_limbTable_self (f : ℕ → L10) (count index : ℕ) :
    limbLookup (limbTable f count) index f = f index := by
  rw [limbLookup_limbTable]
  split_ifs <;> rfl

theorem limbGet_limbTable (f : ℕ → L10) {count index : ℕ} (h : index < count) :
    limbGet (limbTable f count) index = f index := by
  unfold limbGet
  rw [limbLookup_limbTable]
  simp [h]

@[simp] theorem LimbTables.build_tables (tables : Tables) : (LimbTables.build tables).tables = tables := rfl

theorem LimbTables.certAt_eq (tables : Tables) (depth : ℕ) :
    (LimbTables.build tables).certAt depth = certLookup tables depth := by
  unfold LimbTables.certAt LimbTables.build
  simp only [List.getElem?_toArray, List.getElem?_map]
  by_cases h : depth < tables.shape.depthMax + 1
  · rw [List.getElem?_range h]
    rfl
  · rw [List.getElem?_eq_none (by simpa using h)]
    rfl

theorem LimbTables.isViable_eq (tables : Tables) (depth previous digit : ℕ) :
    (LimbTables.build tables).isViable depth previous digit = childViable tables.shape depth digit previous := by
  unfold LimbTables.isViable
  split_ifs with h
  · simp only [Bool.and_eq_true, decide_eq_true_eq] at h
    unfold LimbTables.build
    simp only [List.getElem?_toArray, List.getElem?_map]
    by_cases hlt : (depth * 16 + previous) * 16 + digit < 256 * (tables.shape.depthMax + 1)
    · rw [List.getElem?_range hlt]
      simp only [Option.map_some]
      congr 1 <;> omega
    · rw [List.getElem?_eq_none (by simpa using hlt)]
      rfl
  · rfl

theorem LimbTables.step_eq (tables : Tables) (depth : ℕ) {digit : ℕ} (h : digit < 16) :
    (LimbTables.build tables).step depth digit =
      L10.ofNat decimalBase (digit * pairWeight tables.shape depth) := by
  unfold LimbTables.step
  rw [show (LimbTables.build tables).steps = limbTable (stepValue tables.shape) _ from rfl,
    LimbTables.build_tables, limbLookup_limbTable_self]
  simp only [stepValue]
  rw [show (depth * 16 + digit) % 16 = digit by omega, show (depth * 16 + digit) / 16 = depth by omega]

theorem LimbTables.negStep2_eq (tables : Tables) (depth : ℕ) {digit : ℕ} (h : digit < 16) :
    (LimbTables.build tables).negStep2 depth digit = L10.ofNat binaryBase
      (binaryModulus - digit * pairWeight tables.shape depth % binaryModulus) := by
  unfold LimbTables.negStep2
  rw [show (LimbTables.build tables).negSteps2 = limbTable (TriPal.negStep2 tables.shape) _ from rfl,
    LimbTables.build_tables, limbLookup_limbTable_self]
  simp only [TriPal.negStep2]
  rw [show (depth * 16 + digit) % 16 = digit by omega, show (depth * 16 + digit) / 16 = depth by omega]

theorem LimbTables.negStep5_eq (tables : Tables) (depth : ℕ) {digit : ℕ} (h : digit < 16) :
    (LimbTables.build tables).negStep5 depth digit = L10.ofNat quinaryBase
      (quinaryModulus - digit * pairWeight tables.shape depth % quinaryModulus) := by
  unfold LimbTables.negStep5
  rw [show (LimbTables.build tables).negSteps5 = limbTable (TriPal.negStep5 tables.shape) _ from rfl,
    LimbTables.build_tables, limbLookup_limbTable_self]
  simp only [TriPal.negStep5]
  rw [show (depth * 16 + digit) % 16 = digit by omega, show (depth * 16 + digit) / 16 = depth by omega]

theorem LimbTables.width_eq (tables : Tables) (fixed : ℕ) :
    (LimbTables.build tables).width fixed = L10.ofNat decimalBase (middleWidth tables.shape fixed) := by
  unfold LimbTables.width
  rw [show (LimbTables.build tables).widths = limbTable (widthValue tables.shape) _ from rfl,
    LimbTables.build_tables, limbLookup_limbTable_self]
  rfl

theorem LimbTables.digitPower2_eq (tables : Tables) (position : ℕ) {digit : ℕ} (h : digit < 10) :
    (LimbTables.build tables).digitPower2 position digit = L10.ofNat binaryBase (digit * 10 ^ position) := by
  unfold LimbTables.digitPower2
  rw [show (LimbTables.build tables).digitPowers2 = limbTable TriPal.digitPower2 _ from rfl,
    limbLookup_limbTable_self]
  simp only [TriPal.digitPower2]
  rw [show (position * 10 + digit) % 10 = digit by omega, show (position * 10 + digit) / 10 = position by omega]

theorem LimbTables.digitPower5_eq (tables : Tables) (position : ℕ) {digit : ℕ} (h : digit < 10) :
    (LimbTables.build tables).digitPower5 position digit = L10.ofNat quinaryBase (digit * 10 ^ position) := by
  unfold LimbTables.digitPower5
  rw [show (LimbTables.build tables).digitPowers5 = limbTable TriPal.digitPower5 _ from rfl,
    limbLookup_limbTable_self]
  simp only [TriPal.digitPower5]
  rw [show (position * 10 + digit) % 10 = digit by omega, show (position * 10 + digit) / 10 = position by omega]

theorem LimbTables.power10_eq (tables : Tables) (exponent : ℕ) :
    (LimbTables.build tables).power10 exponent = 10 ^ exponent := tableOf_getD _ _ _

theorem LimbTables.power2_eq (tables : Tables) (exponent : ℕ) :
    (LimbTables.build tables).power2 exponent = 2 ^ exponent := tableOf_getD _ _ _

theorem LimbTables.ok_spec {tables : Tables} (h : (LimbTables.build tables).ok = true) :
    tables.shape.bits ≤ 512 ∧ ∀ entry ∈ tables.certs, entry.2.exponent ≤ 110 := by
  simp only [LimbTables.build, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at h
  exact ⟨h.1, h.2⟩

/-! ## Quinary moduli -/

theorem quinary_split (exponent : ℕ) : 5 ^ exponent = quinaryBase ^ (exponent / 12) * 5 ^ (exponent % 12) := by
  rw [quinaryBase_eq, ← pow_mul, ← pow_add, Nat.div_add_mod]

theorem quinary_partial_dvd (exponent : ℕ) : 5 ^ (exponent % 12) ∣ quinaryBase := by
  rw [quinaryBase_eq]
  exact Nat.pow_dvd_pow 5 (Nat.mod_lt _ (by norm_num)).le

theorem quinary_partial_le (exponent : ℕ) : 5 ^ (exponent % 12) ≤ quinaryBase :=
  Nat.le_of_dvd quinaryBase_pos (quinary_partial_dvd exponent)

theorem quinary_dvd {exponent : ℕ} (h : exponent ≤ 120) : 5 ^ exponent ∣ quinaryBase ^ 10 := by
  rw [← quinaryModulus, quinaryModulus_eq]
  exact Nat.pow_dvd_pow 5 h

theorem quinary_double_lt {exponent : ℕ} (h : exponent ≤ 110) : 2 * 5 ^ exponent < quinaryBase ^ 10 := by
  rw [← quinaryModulus, quinaryModulus_eq]
  calc 2 * 5 ^ exponent < 5 * 5 ^ exponent := by have := pow_pos (show 0 < 5 by norm_num) exponent; omega
    _ = 5 ^ (exponent + 1) := by ring
    _ ≤ 5 ^ 120 := Nat.pow_le_pow_right (by norm_num) (by omega)

theorem truncate_toNat_quinary {exponent : ℕ} {x : L10} (hx : x.Normal quinaryBase) :
    (x.truncate (exponent / 12) (5 ^ (exponent % 12))).toNat quinaryBase = x.toNat quinaryBase % 5 ^ exponent := by
  rw [L10.toNat_truncate (by positivity) (quinary_partial_dvd exponent) hx, ← quinary_split]

theorem truncate_normal_quinary (exponent : ℕ) {x : L10} (hx : x.Normal quinaryBase) :
    (x.truncate (exponent / 12) (5 ^ (exponent % 12))).Normal quinaryBase :=
  L10.normal_truncate (quinary_partial_le exponent) hx _

/-! ## The certificate in limbs -/

theorem buildCert_modulus (shape : Shape) (level : PlanLevel) :
    (buildCert shape level).modulus = 5 ^ (buildCert shape level).exponent := rfl

theorem affine_toNat {cert : LevelCert} (hmodulus : cert.modulus = 5 ^ cert.exponent) (hK : cert.exponent ≤ 110)
    (window : Window) (x : L10) :
    ((LCert.build cert).affine (LWindow.build cert.modulus window) x).toNat quinaryBase =
      (window.lambda * x.toNat quinaryBase + window.shift) % cert.modulus := by
  have hdvd := quinary_dvd (show cert.exponent ≤ 120 by omega)
  unfold LCert.affine
  simp only [LCert.build, LWindow.build]
  rw [truncate_toNat_quinary (L10.normal_add (L10.normal_mul quinaryBase_pos _ _) (L10.normal_ofNat quinaryBase_pos _)),
    L10.toNat_add (L10.normal_mul quinaryBase_pos _ _) (L10.normal_ofNat quinaryBase_pos _),
    L10.toNat_mul quinaryBase_pos, L10.toNat_ofNat quinaryBase_pos, L10.toNat_ofNat quinaryBase_pos, ← hmodulus]
  rw [← hmodulus] at hdvd
  apply eq_of_natCast_eq (Nat.mod_lt _ (by rw [hmodulus]; positivity)) (Nat.mod_lt _ (by rw [hmodulus]; positivity))
  rw [ZMod.natCast_mod, ZMod.natCast_mod]
  simp only [natCast_mod_of_dvd hdvd, Nat.cast_add, Nat.cast_mul]

theorem affine_normal (cert : LevelCert) (window : Window) (x : L10) :
    ((LCert.build cert).affine (LWindow.build cert.modulus window) x).Normal quinaryBase :=
  truncate_normal_quinary _ (L10.normal_add (L10.normal_mul quinaryBase_pos _ _)
    (L10.normal_ofNat quinaryBase_pos _))

/-! ## Windows -/

/-- `decide (bound < x)` does not change when the bound is clamped to a modulus above `x`. -/
theorem decide_min_lt {bound modulus x : ℕ} (hx : x < modulus) :
    decide (min bound modulus < x) = decide (bound < x) := by
  apply Bool.eq_iff_iff.mpr
  simp only [decide_eq_true_eq]
  constructor
  · intro h
    rcases le_total bound modulus with hle | hle
    · rwa [min_eq_left hle] at h
    · rw [min_eq_right hle] at h; omega
  · intro h; exact lt_of_le_of_lt (min_le_left _ _) h

theorem windowEntry_of_mem {shape : Shape} {level : PlanLevel} {window : Window}
    (hwindow : window ∈ (buildCert shape level).windows) {digit : ℕ} (hdigit : digit < 16) :
    windowEntry window digit =
      ⟨window.lambda * (digit * pairWeight shape level.depth % (buildCert shape level).modulus) %
          (buildCert shape level).modulus,
        window.bound + window.lambda * (digit * pairWeight shape level.depth % (buildCert shape level).modulus) %
          (buildCert shape level).modulus,
        decide (window.bound + window.lambda * (digit * pairWeight shape level.depth %
          (buildCert shape level).modulus) % (buildCert shape level).modulus < (buildCert shape level).modulus),
        window.bound + window.lambda * (digit * pairWeight shape level.depth % (buildCert shape level).modulus) %
          (buildCert shape level).modulus - (buildCert shape level).modulus⟩ := by
  have hmem := hwindow
  simp only [buildCert, List.mem_map] at hmem
  obtain ⟨lambda, _, rfl⟩ := hmem
  unfold windowEntry
  rw [digitTable_getD _ _ hdigit]
  rfl

theorem digitTerms_getD {shape : Shape} {level : PlanLevel} {digit : ℕ} (hdigit : digit < 16) :
    (buildCert shape level).digitTerms.getD digit 0 =
      digit * pairWeight shape level.depth % (buildCert shape level).modulus := by
  simp [buildCert, Array.getD, hdigit]

theorem windowFiresLimbs_eq {shape : Shape} {level : PlanLevel} (hK : level.exponent ≤ 110) {window : Window}
    (hwindow : window ∈ (buildCert shape level).windows) {digit : ℕ} (hdigit : digit < 16) {start : ℕ}
    (hstart : start < (buildCert shape level).modulus) {fixedPart : L10} (hnormal : fixedPart.Normal quinaryBase)
    (hfixed : fixedPart.toNat quinaryBase =
      (window.lambda * start + window.shift) % (buildCert shape level).modulus) :
    windowFiresLimbs fixedPart (LWindow.build (buildCert shape level).modulus window) digit =
      decide (window.bound < (window.lambda * ((start + (buildCert shape level).modulus -
        (buildCert shape level).digitTerms.getD digit 0) % (buildCert shape level).modulus) + window.shift) %
          (buildCert shape level).modulus) := by
  have hdouble : 2 * (buildCert shape level).modulus < quinaryBase ^ 10 := quinary_double_lt hK
  have hQ : 0 < (buildCert shape level).modulus := by simp [buildCert]
  rw [digitTerms_getD hdigit]
  unfold windowFiresLimbs LWindow.build
  simp only
  rw [limbGet_limbTable _ hdigit, limbGet_limbTable _ hdigit, limbGet_limbTable _ hdigit, digitTable_getD _ _ hdigit]
  simp only [windowEntry_of_mem hwindow hdigit]
  generalize hQdef : (buildCert shape level).modulus = modulus at *
  generalize htDef : digit * pairWeight shape level.depth % modulus = t
  have htLt : t < modulus := htDef ▸ Nat.mod_lt _ hQ
  have htermLt : window.lambda * t % modulus < modulus := Nat.mod_lt _ hQ
  have hclampedLe : min window.bound modulus ≤ modulus := min_le_right _ _
  have hF : fixedPart.toNat quinaryBase < modulus := by rw [hfixed]; exact Nat.mod_lt _ hQ
  rw [L10.lt_eq hnormal (L10.normal_ofNat quinaryBase_pos _), L10.lt_eq (L10.normal_ofNat quinaryBase_pos _) hnormal,
    L10.lt_eq (L10.normal_ofNat quinaryBase_pos _) hnormal,
    L10.toNat_ofNat_of_lt quinaryBase_pos (by omega), L10.toNat_ofNat_of_lt quinaryBase_pos (by omega),
    L10.toNat_ofNat_of_lt quinaryBase_pos (by omega)]
  have hcorrect := windowFiresFast_correct hQ window.lambda window.shift (min window.bound modulus) start t htLt
  rw [← decide_min_lt (bound := window.bound) (Nat.mod_lt _ hQ), ← hcorrect, ← hfixed]
  unfold windowFiresFast
  by_cases hlt : fixedPart.toNat quinaryBase < window.lambda * t % modulus
  · simp only [decide_true, ite_true, hlt, show ¬ window.lambda * t % modulus ≤ fixedPart.toNat quinaryBase by omega,
      ite_false]
  · simp only [hlt, decide_false, Bool.false_eq_true, ite_false,
      show window.lambda * t % modulus ≤ fixedPart.toNat quinaryBase by omega, ite_true]

theorem slowWindow_eq {shape : Shape} {level : PlanLevel} (hK : level.exponent ≤ 110) (window : Window)
    (target : L10) :
    (LWindow.build (buildCert shape level).modulus window).bound.lt
        ((LCert.build (buildCert shape level)).affine (LWindow.build (buildCert shape level).modulus window) target) =
      decide (window.bound < (window.lambda * target.toNat quinaryBase + window.shift) %
        (buildCert shape level).modulus) := by
  have hQ : 0 < (buildCert shape level).modulus := by simp [buildCert]
  have hdouble : 2 * (buildCert shape level).modulus < quinaryBase ^ 10 := quinary_double_lt hK
  have hbound : (LWindow.build (buildCert shape level).modulus window).bound =
      L10.ofNat quinaryBase (min window.bound (buildCert shape level).modulus) := rfl
  rw [hbound, L10.lt_eq (L10.normal_ofNat quinaryBase_pos _) (affine_normal _ _ _),
    affine_toNat (buildCert_modulus shape level) hK]
  rw [L10.toNat_ofNat_of_lt quinaryBase_pos (by have := min_le_right window.bound (buildCert shape level).modulus; omega)]
  exact decide_min_lt (Nat.mod_lt _ hQ)

theorem target_toNat {shape : Shape} {level : PlanLevel} (hK : level.exponent ≤ 110) {start : L10}
    (hstart : start.Normal quinaryBase) (hstartLt : start.toNat quinaryBase < (buildCert shape level).modulus)
    {digit : ℕ} (hdigit : digit < 16) :
    ((L10.add quinaryBase start (limbGet (LCert.build (buildCert shape level)).negTerms digit)).truncate
        (LCert.build (buildCert shape level)).limbCount (LCert.build (buildCert shape level)).partialModulus).toNat
        quinaryBase =
      (start.toNat quinaryBase + (buildCert shape level).modulus - (buildCert shape level).digitTerms.getD digit 0) %
        (buildCert shape level).modulus ∧
    ((L10.add quinaryBase start (limbGet (LCert.build (buildCert shape level)).negTerms digit)).truncate
        (LCert.build (buildCert shape level)).limbCount (LCert.build (buildCert shape level)).partialModulus).Normal
        quinaryBase := by
  have hQ : 0 < (buildCert shape level).modulus := by simp [buildCert]
  have hdouble : 2 * (buildCert shape level).modulus < quinaryBase ^ 10 := quinary_double_lt hK
  have hterm : (buildCert shape level).digitTerms.getD digit 0 < (buildCert shape level).modulus := by
    rw [digitTerms_getD hdigit]
    exact Nat.mod_lt _ hQ
  simp only [LCert.build]
  rw [limbGet_limbTable _ hdigit]
  generalize (buildCert shape level).digitTerms.getD digit 0 = t at *
  have hnormal := L10.normal_add hstart (L10.normal_ofNat (n := (buildCert shape level).modulus - t) quinaryBase_pos)
  refine ⟨?_, truncate_normal_quinary _ hnormal⟩
  rw [truncate_toNat_quinary hnormal, ← buildCert_modulus, L10.toNat_add hstart (L10.normal_ofNat quinaryBase_pos _),
    L10.toNat_ofNat_of_lt quinaryBase_pos (by omega),
    Nat.mod_eq_of_lt (a := L10.toNat quinaryBase start + ((buildCert shape level).modulus - t)) (by omega),
    Nat.add_sub_assoc hterm.le]

theorem rule2Limbs_some {shape : Shape} {level : PlanLevel} (hK : level.exponent ≤ 110) {start : L10}
    (hstart : start.Normal quinaryBase) (hstartLt : start.toNat quinaryBase < (buildCert shape level).modulus)
    {digit : ℕ} (hdigit : digit < 16) :
    rule2Limbs (some (LCert.build (buildCert shape level), start,
        (LCert.build (buildCert shape level)).fastWindows.map fun window =>
          (window, (LCert.build (buildCert shape level)).affine window start))) digit =
      (buildCert shape level).windows.any fun window =>
        decide (window.bound < (window.lambda * ((start.toNat quinaryBase + (buildCert shape level).modulus -
          (buildCert shape level).digitTerms.getD digit 0) % (buildCert shape level).modulus) + window.shift) %
            (buildCert shape level).modulus) := by
  have hQ : 0 < (buildCert shape level).modulus := by simp [buildCert]
  obtain ⟨htarget, htargetNormal⟩ := target_toNat hK hstart hstartLt hdigit
  have hfast : (LCert.build (buildCert shape level)).fastWindows =
      ((buildCert shape level).windows.take fastWindowCount).map
        (LWindow.build (buildCert shape level).modulus) := by
    rw [List.map_take]; rfl
  have hslow : (LCert.build (buildCert shape level)).slowWindows =
      ((buildCert shape level).windows.drop fastWindowCount).map
        (LWindow.build (buildCert shape level).modulus) := by
    rw [List.map_drop]; rfl
  have hunfold : ∀ (cert : LCert) (start : L10) (pairs : List (LWindow × L10)),
      rule2Limbs (some (cert, start, pairs)) digit =
        (pairs.any (fun pair => windowFiresLimbs pair.2 pair.1 digit) ||
          cert.slowWindows.any fun window => window.bound.lt (cert.affine window
            ((L10.add quinaryBase start (limbGet cert.negTerms digit)).truncate cert.limbCount
              cert.partialModulus))) := fun _ _ _ => rfl
  rw [hunfold, hfast, hslow, List.map_map, List.any_map, List.any_map]
  conv_rhs => rw [← List.take_append_drop fastWindowCount (buildCert shape level).windows, List.any_append]
  refine congrArg₂ (fun first second => first || second) ?_ ?_
  · apply any_congr_mem
    intro window hwindow
    exact windowFiresLimbs_eq hK (List.mem_of_mem_take hwindow) hdigit hstartLt
      (affine_normal _ _ _) (affine_toNat (buildCert_modulus shape level) hK _ _)
  · apply any_congr_mem
    intro window _
    simp only [Function.comp_apply]
    rw [slowWindow_eq hK window, htarget]

/-! ## Rule 2 on a node -/

/-- The limb prefix `lp` stands for the prefix `p` of a node with value `value`: same exponent and digit count,
and residues of `reversed - value` modulo `2^570` and `5^120`. -/
def PrefixRel (value : ℕ) : Option LPrefix → Option Prefix → Prop
  | none, none => True
  | some lp, some p => lp.exponent = p.exponent ∧ lp.length = p.length ∧
      lp.residue2.Normal binaryBase ∧ lp.residue5.Normal quinaryBase ∧
      ((lp.residue2.toNat binaryBase : ℕ) : ZMod binaryModulus) = (p.reversed : ZMod binaryModulus) - value ∧
      ((lp.residue5.toNat quinaryBase : ℕ) : ZMod quinaryModulus) = (p.reversed : ZMod quinaryModulus) - value
  | _, _ => False

theorem start_eq {exponent residue reversed value : ℕ} (hK : exponent ≤ 120)
    (h : (residue : ZMod quinaryModulus) = (reversed : ZMod quinaryModulus) - value) :
    residue % 5 ^ exponent = (reversed % 5 ^ exponent + 5 ^ exponent - value % 5 ^ exponent) % 5 ^ exponent := by
  have hQ : 0 < 5 ^ exponent := by positivity
  have hdvd : 5 ^ exponent ∣ quinaryModulus := quinary_dvd hK
  apply eq_of_natCast_eq (Nat.mod_lt _ hQ) (Nat.mod_lt _ hQ)
  have hcast := congrArg (ZMod.castHom hdvd (ZMod (5 ^ exponent))) h
  simp only [map_natCast, map_sub] at hcast
  have hle : value % 5 ^ exponent ≤ reversed % 5 ^ exponent + 5 ^ exponent := by
    have := Nat.mod_lt value hQ; omega
  rw [ZMod.natCast_mod, ZMod.natCast_mod, hcast, Nat.cast_sub hle, Nat.cast_add, ZMod.natCast_mod,
    ZMod.natCast_mod, ZMod.natCast_self]
  ring

theorem rule2Limbs_eq {bits : ℕ} {plan : List PlanLevel} (hok : (LimbTables.build (Tables.build bits plan)).ok = true)
    {node : LNode} {original : Node} (hdepth : node.depth = original.depth) {value : ℕ}
    (hprefix : PrefixRel value node.prefixInfo original.prefixInfo) {digit : ℕ} (hdigit : digit < 16) :
    rule2Limbs ((LimbTables.build (Tables.build bits plan)).rule2Base node) digit =
      rule2Fast ((Tables.build bits plan).rule2Base original value) digit := by
  have hcerts := (LimbTables.ok_spec hok).2
  unfold LimbTables.rule2Base Tables.rule2Base
  rw [LimbTables.certAt_eq, hdepth]
  unfold certLookup
  rcases hnode : node.prefixInfo with _ | lp <;> rcases horig : original.prefixInfo with _ | p <;>
    rw [hnode, horig] at hprefix <;> simp only [PrefixRel] at hprefix
  · rfl
  · obtain ⟨_, hlength, _, hnormal5, _, hcast5⟩ := hprefix
    rcases hfind : (Tables.build bits plan).certs.find? (fun entry => entry.1 == original.depth) with _ | ⟨key, cert⟩
    · simp only [hfind, Option.map_none]
      rfl
    · have hmem := List.mem_of_find?_eq_some hfind
      have hK := hcerts _ hmem
      simp only [Tables.build, List.mem_map] at hmem
      obtain ⟨level, _, hlevel⟩ := hmem
      simp only [Prod.mk.injEq] at hlevel
      obtain ⟨_, rfl⟩ := hlevel
      simp only [hfind, Option.map_some, hlength]
      rw [show (LCert.build (buildCert (Shape.ofBits bits) level)).cert = buildCert (Shape.ofBits bits) level from rfl]
      split_ifs with hle
      · have hK' : level.exponent ≤ 110 := hK
        have hQ : 0 < (buildCert (Shape.ofBits bits) level).modulus := by simp [buildCert]
        have hstartNormal := truncate_normal_quinary (buildCert (Shape.ofBits bits) level).exponent hnormal5
        have hstart := truncate_toNat_quinary (exponent := (buildCert (Shape.ofBits bits) level).exponent) hnormal5
        have := rule2Limbs_some (shape := Shape.ofBits bits) hK' hstartNormal
          (by rw [hstart]; exact Nat.mod_lt _ hQ) hdigit
        rw [show (LCert.build (buildCert (Shape.ofBits bits) level)).limbCount =
            (buildCert (Shape.ofBits bits) level).exponent / 12 from rfl,
          show (LCert.build (buildCert (Shape.ofBits bits) level)).partialModulus =
            5 ^ ((buildCert (Shape.ofBits bits) level).exponent % 12) from rfl]
        rw [this, rule2Fast_some _ _ _ _ hdigit, hstart,
          start_eq (show (buildCert (Shape.ofBits bits) level).exponent ≤ 120 by simp [buildCert]; omega) hcast5]
        rfl
      · rfl

end TriPal
