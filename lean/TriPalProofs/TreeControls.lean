import TriPalProofs.TreeSound

/-!
# Positive controls for the tree checker (kernel-evaluated, no `native_decide`)

The tree reports exactly the known tri-palindromes 1, 3, 5, 7 and 9 at bit lengths 1 to 4 (docs/VERIFICATION.md,
"Small integer checks run for this section").
-/

namespace TriPal

theorem treeReportsSmallHits :
    (searchBitLength 1).hits = [1] ∧ (searchBitLength 2).hits = [3] ∧ (searchBitLength 3).hits = [5, 7] ∧
      (searchBitLength 4).hits = [9] := by decide +kernel

end TriPal
