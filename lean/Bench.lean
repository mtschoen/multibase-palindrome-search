import TriPalChecker

/-!
# Throughput benchmark and count comparison

All modes print, per bit length, `bits B nodes N prunes P hits [..]` (version 1 prints no prunes), then a summary
line with total nodes, elapsed milliseconds and nodes per second. Timings are rough: other jobs may share the CPU.

    lake exe bench v1 FIRST LAST                        milestone 1 checker (Rule 1 only), one thread
    lake exe bench serial FIRST LAST [PLAN_DIR]          checker version 2, one thread
    lake exe bench parallel FIRST LAST SPLIT [PLAN_DIR]  version 2, subtrees below depth SPLIT as tasks
    lake exe bench sample BITS PLAN_DIR DEPTH STRIDE [SPLIT]
        version 2 on every STRIDE-th node at depth DEPTH of one bit length (a bounded sample of full subtrees);
        one thread, or tasks below depth SPLIT when given
    lake exe bench compare BITS PLAN_DIR DEPTH1 STRIDE1 DEPTH2 STRIDE2
        before and after on the same deep nodes: version 1, version 2 without plan, version 2 with plan

PLAN_DIR holds `<bits>.plan` files (experiments/dual_lattice/plan_format.md); a missing file means no Rule 2 at that
length. The plan's `negabs` and `span` are not used; the bench reports how many windows they match after recomputing
them from the checker's own orbit masks.
-/

open TriPal

deriving instance Inhabited for TriPal.PlanLevel
deriving instance Inhabited for TriPal.Node

/-- Parse a plan file into levels; also returns the file's `(lambda, negabs, span)` per level for the comparison. -/
def parsePlan (text : String) : List PlanLevel × List (List (Nat × Nat × Nat)) := Id.run do
  let mut levels : Array PlanLevel := #[]
  let mut rows : Array (List (Nat × Nat × Nat)) := #[]
  for line in text.splitOn "\n" do
    let fields := (line.trimAscii.toString.splitOn " ").filter (· ≠ "")
    match fields with
    | ["level", depth] =>
      levels := levels.push ⟨depth.toNat!, 0, []⟩
      rows := rows.push []
    | ["modulus_exponent", exponent] =>
      let last := levels.back!
      levels := levels.pop.push { last with exponent := exponent.toNat! }
    | ["window", lambda, negabs, span] =>
      let last := levels.back!
      levels := levels.pop.push { last with lambdas := last.lambdas ++ [lambda.toNat!] }
      let lastRows := rows.back!
      rows := rows.pop.push (lastRows ++ [(lambda.toNat!, negabs.toNat!, span.toNat!)])
    | _ => pure ()
  return (levels.toList, rows.toList)

def loadPlan (directory : Option String) (bits : Nat) : IO (List PlanLevel × Nat × Nat) := do
  match directory with
  | none => return ([], 0, 0)
  | some path =>
    let file : System.FilePath := path ++ "/" ++ toString bits ++ ".plan"
    if !(← file.pathExists) then return ([], 0, 0)
    let (levels, rows) := parsePlan (← IO.FS.readFile file)
    let tables := Tables.build bits levels
    let mut matching := 0
    let mut total := 0
    for (level, levelRows) in levels.zip rows do
      let cert := buildCert tables.shape level
      for (window, (_, negabs, span)) in cert.windows.zip levelRows do
        total := total + 1
        if window.shift % cert.modulus == negabs && window.bound == span then matching := matching + 1
    return (levels, matching, total)

def report (label : String) (nodes milliseconds : Nat) : IO Unit := do
  let rate := if milliseconds == 0 then 0 else nodes * 1000 / milliseconds
  IO.println s!"{label}: nodes {nodes}, elapsed {milliseconds} ms, nodes per second {rate}"

def runRange (first last : Nat) (directory : Option String) (run : List PlanLevel → Nat → Count) : IO Unit := do
  let mut totalNodes := 0
  let mut totalMilliseconds := 0
  for bits in [first:last + 1] do
    let (plan, matching, total) ← loadPlan directory bits
    let start ← IO.monoNanosNow
    let count := run plan bits
    IO.println s!"bits {bits} nodes {count.nodes} prunes {count.prunes} hits {count.hits} plan_windows_matching {matching}/{total}"
    let stop ← IO.monoNanosNow
    totalNodes := totalNodes + count.nodes
    totalMilliseconds := totalMilliseconds + (stop - start) / 1000000
  report s!"bits {first}..{last}" totalNodes totalMilliseconds

/-- Nodes at `depth` below `node` (examined descents only), in search order. -/
partial def frontier (tables : Tables) (depth : Nat) (node : Node) : List Node :=
  if node.depth == depth then [node]
  else if node.depth + 1 ≥ tables.shape.depthMax then []
  else (tables.candidates node.depth node.previous).flatMap fun digit =>
    match tables.childOutcome node false digit with
    | .descend child => frontier tables depth child
    | _ => []

def everyNth (stride : Nat) (nodes : List Node) : List Node :=
  (nodes.zipIdx.filter fun (_, position) => position % stride == 0).map (·.1)

def sample (bits : Nat) (directory : String) (depth stride : Nat) (split : Option Nat) : IO Unit := do
  let (plan, matching, total) ← loadPlan (some directory) bits
  let tables := Tables.build bits plan
  let nodes := frontier tables depth Node.root
  let chosen := (nodes.zipIdx.filter fun (_, index) => index % stride == 0).map (·.1)
  IO.println s!"bits {bits} plan_windows_matching {matching}/{total} frontier_depth {depth} frontier_nodes {nodes.length} sampled {chosen.length}"
  let remaining := tables.shape.depthMax - depth
  let start ← IO.monoNanosNow
  let counts := match split with
    | none => chosen.map fun node => tables.visit remaining node
    | some splitDepth =>
      let tasks := chosen.map fun node => tables.visitParallel splitDepth remaining node
      tasks.map Task.get
  let total := Count.sum counts
  IO.println s!"sampled subtrees: nodes {total.nodes} prunes {total.prunes} hits {total.hits}"
  let stop ← IO.monoNanosNow
  report s!"bits {bits} sample" total.nodes ((stop - start) / 1000000)

/-- Before and after on the same deep nodes of one bit length: every `stride1`-th node at `depth1`, the nodes at
`depth2` below those, every `stride2`-th of them. Runs checker version 1 (Rule 1 only), version 2 without plans (the
same tree as version 1) and version 2 with the plan on those subtrees, all on one thread. -/
def compare (bits : Nat) (directory : String) (depth1 stride1 depth2 stride2 : Nat) : IO Unit := do
  let (plan, _, _) ← loadPlan (some directory) bits
  let withPlan := Tables.build bits plan
  let withoutPlan := Tables.build bits []
  let firstNodes := everyNth stride1 (frontier withPlan depth1 Node.root)
  let nodes := firstNodes.flatMap (frontier withPlan depth2)
  let chosen := everyNth stride2 nodes
  IO.println s!"bits {bits}: {firstNodes.length} nodes at depth {depth1}, {nodes.length} below them at depth {depth2}, sampled {chosen.length}"
  let remaining := withPlan.shape.depthMax - depth2
  let time (label : String) (run : Node → Nat) : IO Unit := do
    let begin ← IO.monoNanosNow
    let total := (chosen.map run).foldl (· + ·) 0
    IO.println s!"{label}: nodes {total}"
    let finish ← IO.monoNanosNow
    report label total ((finish - begin) / 1000000)
  time "version 1 (Rule 1)" fun node => (visit withPlan.shape remaining node.depth node.low node.top node.previous).nodes
  time "version 2 without plan (Rule 1)" fun node => (withoutPlan.visit remaining node).nodes
  time "version 2 with plan (Rules 1 and 2)" fun node => (withPlan.visit remaining node).nodes

def main (arguments : List String) : IO Unit := do
  match arguments with
  | ["v1", first, last] =>
    let mut totalNodes := 0
    let mut totalMilliseconds := 0
    for bits in [first.toNat!:last.toNat! + 1] do
      let start ← IO.monoNanosNow
      let tally := searchBitLength bits
      IO.println s!"bits {bits} nodes {tally.nodes} hits {tally.hits}"
      let stop ← IO.monoNanosNow
      totalNodes := totalNodes + tally.nodes
      totalMilliseconds := totalMilliseconds + (stop - start) / 1000000
    report s!"v1 bits {first}..{last}" totalNodes totalMilliseconds
  | ["serial", first, last] => runRange first.toNat! last.toNat! none search
  | ["serial", first, last, directory] => runRange first.toNat! last.toNat! (some directory) search
  | ["parallel", first, last, split] =>
    runRange first.toNat! last.toNat! none (fun plan bits => searchParallel plan split.toNat! bits)
  | ["parallel", first, last, split, directory] =>
    runRange first.toNat! last.toNat! (some directory) (fun plan bits => searchParallel plan split.toNat! bits)
  | ["sample", bits, directory, depth, stride] => sample bits.toNat! directory depth.toNat! stride.toNat! none
  | ["sample", bits, directory, depth, stride, split] =>
    sample bits.toNat! directory depth.toNat! stride.toNat! (some split.toNat!)
  | ["compare", bits, directory, depth1, stride1, depth2, stride2] =>
    compare bits.toNat! directory depth1.toNat! stride1.toNat! depth2.toNat! stride2.toNat!
  | _ => IO.eprintln "usage: see Bench.lean"
