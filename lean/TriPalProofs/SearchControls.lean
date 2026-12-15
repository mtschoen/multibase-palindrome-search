import TriPalProofs.SearchSound

/-!
# Positive controls for checker version 2 (kernel-evaluated, no `native_decide`)
-/

namespace TriPal

theorem searchReportsSmallHits :
    (search [] 1).hits = [1] ∧ (search [] 2).hits = [3] ∧ (search [] 3).hits = [5, 7] ∧
      (search [] 4).hits = [9] := by decide +kernel

/-- The task-parallel search gives the same hits (here split at the root). -/
theorem searchParallelReportsNine : (searchParallel [] 0 4).hits = [9] := by
  rw [searchParallel_eq]
  decide +kernel

end TriPal
