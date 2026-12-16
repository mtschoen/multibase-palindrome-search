import TriPalProofs

/-! Run with `lake env lean AxiomReport.lean` after `lake build`. -/

-- milestone 1
#print axioms TriPal.noTriPalindromeKernel
#print axioms TriPal.treeReportsSmallHits
#print axioms TriPal.searchBitLength_complete
#print axioms TriPal.noHitsInBitLengths_sound
#print axioms TriPal.noHitsBelow2Pow176
#print axioms TriPal.noTriPalindrome
-- milestone 2: checker version 2 (incremental prefix, tasks, Rule 2)
#print axioms TriPal.searchParallel_eq
#print axioms TriPal.searchParallel_complete
#print axioms TriPal.noHitsWithPlans_sound
#print axioms TriPal.searchReportsSmallHits
#print axioms TriPal.searchParallelReportsNine
#print axioms TriPal.noTriPalindromeHex24
#print axioms TriPal.noTriPalindromeHex64
#print axioms TriPal.noTriPalindromeHex80
#print TriPal.noHitsBelow2Pow176._native.native_decide.ax_1_1
#print TriPal.noHitsHex80._native.native_decide.ax_1_1
-- milestone 3: fast step equality, chunks
#print axioms TriPal.Tables.visitFast_eq
#print axioms TriPal.chunkClear_compose
#print axioms TriPal.chunkClear_sound
