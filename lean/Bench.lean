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
        one thread, or tasks below depth SPLIT when given; limb child step (milestone 5)
    lake exe bench samplefast BITS PLAN_DIR DEPTH STRIDE
        the same sample on one thread with the milestone 4 child step (`visitFast`)
    lake exe bench chunks BITS PLAN_DIR DEPTH SIZE SPLIT
        one bit length as frontier chunks of SIZE nodes, with per-chunk and total node and prune counts
    lake exe bench frontiers BITS PLAN_DIR MAX_DEPTH MINIMUM
        frontier sizes at depths 0 to MAX_DEPTH, stopping once one has MINIMUM nodes (for generate_chunks.py)
    lake exe bench profile BITS PLAN_DIR DEPTH STRIDE
        work statistics (windows evaluated, prefix rebuilds) on the same sample as `sample`
    lake exe bench compare BITS PLAN_DIR DEPTH1 STRIDE1 DEPTH2 STRIDE2
        before and after on the same deep nodes: version 1, version 2 without plan, version 2 with plan

PLAN_DIR holds `<bits>.plan` files (experiments/dual_lattice/plan_format.md); a missing file means no Rule 2 at that
length. The plan's `negabs` and `span` are not used; the bench reports how many windows they match after recomputing
them from the checker's own orbit masks.
-/

open TriPal

deriving instance Inhabited for TriPal.PlanLevel
deriving instance Inhabited for TriPal.Node
deriving instance Inhabited for TriPal.Count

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

def sample (bits : Nat) (directory : String) (depth stride : Nat) (split : Option Nat) (limbsOn : Bool) :
    IO Unit := do
  let (plan, matching, total) ← loadPlan (some directory) bits
  let tables := Tables.build bits plan
  let limbs := LimbTables.build tables
  let nodes := frontier tables depth Node.root
  let chosen := (nodes.zipIdx.filter fun (_, index) => index % stride == 0).map (·.1)
  IO.println s!"bits {bits} plan_windows_matching {matching}/{total} frontier_depth {depth} frontier_nodes {nodes.length} sampled {chosen.length}"
  let remaining := tables.shape.depthMax - depth
  let start ← IO.monoNanosNow
  let counts := match split, limbsOn with
    | none, true => chosen.map fun node => limbs.visitEntry remaining node
    | none, false => chosen.map fun node => tables.visitFast remaining node
    | some splitDepth, _ =>
      let tasks := chosen.map fun node => limbs.visitParallel splitDepth remaining node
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

/-- Work statistics on the sample (untrusted, for choosing optimizations): children, leaves, children where Rule 2
applies, windows evaluated, full prefix rebuilds. -/
structure Stats where
  children : Nat := 0
  leaves : Nat := 0
  rule2Children : Nat := 0
  windows : Nat := 0
  fullPrefix : Nat := 0
  prefixDigits : Nat := 0

partial def profileNode (tables : Tables) (node : Node) (stats : Stats) : Stats := Id.run do
  let mut stats := stats
  if node.depth >= tables.shape.depthMax then return stats
  let isLeaf := node.depth + 1 == tables.shape.depthMax
  for digit in tables.candidates node.depth node.previous do
    stats := { stats with children := stats.children + 1 }
    if isLeaf then
      stats := { stats with leaves := stats.leaves + 1 }
      continue
    let shape := tables.shape
    let fixed := node.depth + 1
    let lowNext := node.low + digit * tables.power16 node.depth
    let topNext := digit + 16 * node.top
    let low := topNext * tables.power16 (shape.hexLength - fixed) + lowNext
    match node.prefixInfo, tables.certs.find? (fun entry => entry.1 == node.depth) with
    | some info, some (_, cert) =>
      if cert.exponent ≤ info.length then
        let modulus := cert.modulus
        let target := (info.reversed % modulus + modulus - low % modulus) % modulus
        let mut count := 0
        for window in cert.windows do
          count := count + 1
          if window.bound < (window.lambda * target + window.shift) % modulus then break
        stats := { stats with rule2Children := stats.rule2Children + 1, windows := stats.windows + count }
    | _, _ => pure ()
    match tables.childOutcome node false digit with
    | .descend child =>
      match node.prefixInfo, child.prefixInfo with
      | some above, some info =>
        if info.exponent > above.exponent then
          stats := { stats with fullPrefix := stats.fullPrefix + 1, prefixDigits := stats.prefixDigits + info.length }
        else
          stats := { stats with prefixDigits := stats.prefixDigits + (above.exponent - info.exponent) }
      | _, some info => stats := { stats with fullPrefix := stats.fullPrefix + 1, prefixDigits := stats.prefixDigits + info.length }
      | _, _ => pure ()
      stats := profileNode tables child stats
    | _ => pure ()
  return stats

def profile (bits : Nat) (directory : String) (depth stride : Nat) : IO Unit := do
  let (plan, _, _) ← loadPlan (some directory) bits
  let tables := Tables.build bits plan
  let chosen := everyNth stride (frontier tables depth Node.root)
  let stats := chosen.foldl (fun stats node => profileNode tables node stats) {}
  IO.println s!"children {stats.children} leaves {stats.leaves} rule2_children {stats.rule2Children} windows {stats.windows} full_prefix {stats.fullPrefix} prefix_digits {stats.prefixDigits}"

/-- Nodes and prunes examined above the depth-`depth` frontier (frontier nodes included, their subtrees not). -/
partial def aboveCount (tables : Tables) (depth : Nat) (node : Node) : Count :=
  let isLeaf := node.depth + 1 == tables.shape.depthMax
  Count.sum ((tables.candidates node.depth node.previous).map fun digit =>
    (tables.childOutcome node isLeaf digit).count fun child =>
      if child.depth ≥ depth then Count.empty else aboveCount tables depth child)

/-- Run one bit length as frontier chunks of `size` nodes (the last takes the rest), as the chunk theorems do. -/
def chunks (bits : Nat) (directory : String) (depth size split : Nat) : IO Unit := do
  let (plan, _, _) ← loadPlan (some directory) bits
  let tables := Tables.build bits plan
  let limbs := LimbTables.build tables
  let above := aboveCount tables depth Node.root
  let nodes := tables.frontier depth Node.root
  IO.println s!"bits {bits} frontier depth {depth}: {nodes.length} nodes; above the frontier: nodes {above.nodes} prunes {above.prunes}"
  let remaining := tables.shape.depthMax - depth
  let mut totalNodes := above.nodes
  let mut totalPrunes := above.prunes
  let mut start := 0
  let mut index := 0
  while start < nodes.length do
    let slice := (nodes.drop start).take size
    let begin ← IO.monoNanosNow
    let counts := (gatherTasks (slice.map fun node => limbs.visitParallel split remaining node)).get
    let count := Count.sum counts
    IO.println s!"chunk {index} [{start}, {start + slice.length}): nodes {count.nodes} prunes {count.prunes} hits {count.hits}"
    let finish ← IO.monoNanosNow
    IO.println s!"  elapsed {(finish - begin) / 1000000} ms"
    totalNodes := totalNodes + count.nodes
    totalPrunes := totalPrunes + count.prunes
    start := start + size
    index := index + 1
  IO.println s!"bits {bits} total: nodes {totalNodes} prunes {totalPrunes}"

/-- Frontier sizes at depths 0 to `maxDepth` (each computed from the previous one), for the chunk generator. -/
def frontiers (bits : Nat) (directory : String) (maxDepth minimum : Nat) : IO Unit := do
  let (plan, _, _) ← loadPlan (some directory) bits
  let tables := Tables.build bits plan
  let mut level := [Node.root]
  for depth in [0:maxDepth + 1] do
    IO.println s!"bits {bits} depth {depth} frontier {level.length}"
    if depth + 1 ≥ tables.shape.depthMax || level.length ≥ minimum then break
    level := level.flatMap (tables.frontier 1)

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
  | ["fast", first, last, directory] => runRange first.toNat! last.toNat! (some directory) searchFast
  | ["serial", first, last, directory] => runRange first.toNat! last.toNat! (some directory) search
  | ["parallel", first, last, split] =>
    runRange first.toNat! last.toNat! none (fun plan bits => searchParallel plan split.toNat! bits)
  | ["parallel", first, last, split, directory] =>
    runRange first.toNat! last.toNat! (some directory) (fun plan bits => searchParallel plan split.toNat! bits)
  | ["sample", bits, directory, depth, stride] => sample bits.toNat! directory depth.toNat! stride.toNat! none true
  | ["sample", bits, directory, depth, stride, split] =>
    sample bits.toNat! directory depth.toNat! stride.toNat! (some split.toNat!) true
  | ["samplefast", bits, directory, depth, stride] =>
    sample bits.toNat! directory depth.toNat! stride.toNat! none false
  | ["compare", bits, directory, depth1, stride1, depth2, stride2] =>
    compare bits.toNat! directory depth1.toNat! stride1.toNat! depth2.toNat! stride2.toNat!
  | ["profile", bits, directory, depth, stride] => profile bits.toNat! directory depth.toNat! stride.toNat!
  | ["chunks", bits, directory, depth, size, split] =>
    chunks bits.toNat! directory depth.toNat! size.toNat! split.toNat!
  | ["frontiers", bits, directory, maxDepth, minimum] =>
    frontiers bits.toNat! directory maxDepth.toNat! minimum.toNat!
  | _ => IO.eprintln "usage: see Bench.lean"
