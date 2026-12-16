import TriPalChecker.PlanData
import TriPalProofs.ChunkSound

/-!
# Hex 100 (`2^396 <= n < 2^400`) in proved chunks

TRUST BOUNDARY. Every `hex100...` theorem proved `by native_decide` below is one native computation: bit lengths
397 and 398 whole, bit length 399 as four chunks of its depth-12 frontier (360 nodes) and bit length 400 as two
chunks (166 nodes). `chunkClear_compose` and `chunkClear_sound` (kernel-checked) show the chunks cover each bit
length. Each chunk fits the 20-minute limit under Linux (about 25 to 35 s each on 32 threads). Build with
`lake build TriPalHex100` under WSL; it is not a default target.
-/

namespace TriPal

set_option exponentiation.threshold 512

theorem hex100Bits397 : noHitsWithPlans planHex100 16 397 1 = true := by native_decide
theorem hex100Bits398 : noHitsWithPlans planHex100 16 398 1 = true := by native_decide

theorem hex100Bits399Chunk0 : chunkClear (planHex100 399) 16 399 12 0 90 false = true := by native_decide
theorem hex100Bits399Chunk1 : chunkClear (planHex100 399) 16 399 12 90 180 false = true := by native_decide
theorem hex100Bits399Chunk2 : chunkClear (planHex100 399) 16 399 12 180 270 false = true := by native_decide
theorem hex100Bits399Chunk3 : chunkClear (planHex100 399) 16 399 12 270 0 true = true := by native_decide

theorem hex100Bits400Chunk0 : chunkClear (planHex100 400) 16 400 12 0 83 false = true := by native_decide
theorem hex100Bits400Chunk1 : chunkClear (planHex100 400) 16 400 12 83 0 true = true := by native_decide

theorem bitLengthClear399 : BitLengthClear 399 :=
  chunkClear_sound <| chunkClear_compose (by norm_num) hex100Bits399Chunk0 <|
    chunkClear_compose (by norm_num) hex100Bits399Chunk1 <|
      chunkClear_compose (by norm_num) hex100Bits399Chunk2 hex100Bits399Chunk3

theorem bitLengthClear400 : BitLengthClear 400 :=
  chunkClear_sound <| chunkClear_compose (by norm_num) hex100Bits400Chunk0 hex100Bits400Chunk1

theorem noTriPalindromeHex100 (n : ℕ) (h1 : 2 ^ 396 ≤ n) (h2 : n < 2 ^ 400) :
    ¬ (IsBasePalindrome 2 n ∧ IsBasePalindrome 10 n ∧ IsBasePalindrome 16 n) := by
  apply range_of_bitLengths (first := 397) (count := 4) (by norm_num) _ n (by simpa using h1) (by simpa using h2)
  intro bits hlow hhigh
  interval_cases bits
  · exact noHitsWithPlans_single (by norm_num) hex100Bits397
  · exact noHitsWithPlans_single (by norm_num) hex100Bits398
  · exact bitLengthClear399
  · exact bitLengthClear400

end TriPal
