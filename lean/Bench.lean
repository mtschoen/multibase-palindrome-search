import TriPalChecker

/-!
# Throughput benchmark

`lake exe bench FIRST LAST` runs the Theorem B checker (compiled) on every bit length in `FIRST..LAST` on one
thread and prints, per bit length, the examined nodes, the hits and the elapsed time, then the totals and the
nodes per second. Timings are rough: other jobs may share the CPU.
-/

open TriPal

def main (arguments : List String) : IO Unit := do
  let (first, last) := match arguments with
    | [first, last] => (first.toNat!, last.toNat!)
    | _ => (1, 64)
  let mut totalNodes := 0
  let mut totalMilliseconds := 0
  for bits in [first:last + 1] do
    let start ← IO.monoNanosNow
    let tally := searchBitLength bits
    -- force the result before reading the clock
    let nodes := tally.nodes
    let hits := tally.hits
    IO.println s!"bits {bits} nodes {nodes} hits {hits}"
    let stop ← IO.monoNanosNow
    totalNodes := totalNodes + nodes
    totalMilliseconds := totalMilliseconds + (stop - start) / 1000000
  let rate := if totalMilliseconds == 0 then 0 else totalNodes * 1000 / totalMilliseconds
  IO.println s!"bits {first}..{last}: nodes {totalNodes}, elapsed {totalMilliseconds} ms, nodes per second {rate}"
