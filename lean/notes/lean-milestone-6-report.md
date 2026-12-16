# Lean proof, milestone 6 report

Status: DONE. The chunk generator now splits tasks near the frontier and sizes chunks from the measured rate. Hex
104 was regenerated with the new defaults and rebuilt under WSL: bit length 415 is one native theorem instead of
three, it builds in 144 s instead of 319 s, and the counts still equal the C reference. The hex 118 to 126
projection is redone below with per-bit-length counts. No hex 118 to 126 module was built.

Worktree `C:\Users\mtsch\multibase-palindrome-search-worktrees\lean-proof`, branch `lean-proof` (local only, not
pushed).

- `befdcdb`: generator defaults and the regenerated hex 104.
- The milestone 6 commit that adds this file: the README and this report.

Every long command ran under its own `timeout` of at most 1100 s, one module per command. Other CI jobs ran on the
box throughout (load average 6 to 36, of which up to 32 is this work).

## 1. Generator defaults (`generate_chunks.py`)

- **Split depth.** Each piece now splits at its frontier depth plus 7 (`SPLIT_OFFSET`). A single piece uses the
  shallowest frontier with at least 64 nodes. Bit lengths with no usable frontier (the nearly empty ones) keep 24.
  `--split DEPTH` still overrides every piece. Source: milestone 5, split 16 gave 17.1M nodes/s against 12.0M for
  split 24 on a depth-9 frontier of bit length 415.
- **Rate.** `--rate` defaults to 11e6 nodes/s (`DEFAULT_RATE`), the conservative end of the milestone 5 chunk
  rate (11.4M for the hex 104 chunks, 12M to 19M for samples, 32 threads under WSL). The old 3e6 gave 3 to 6 times
  more chunks than needed.
- `--target` stays 300 s.

## 2. Hex 104 regenerated (WSL, `~/lean-proof` at `befdcdb`)

At 11e6 nodes/s and 300 s, bit length 415 (2,628,124,094 nodes) needs one piece, so it is now
`hex104Bits415 : noHitsWithPlans planHex104 14 415 1 = true` (frontier depth 7 with 94 nodes, split 14). The
plans and their SHA-256 in `TriPalHex104/Plan.lean` are unchanged. The three chunk modules were removed.

| | Milestone 5 | Milestone 6 |
|---|---:|---:|
| Bit 415 native theorems | 3 (split 24) | 1 (split 14) |
| Hex 104 modules (all bit lengths) | 6 | 4 |
| Bit 415 build time | 101 + 112 + 106 = 319 s | 144 s |
| Bits 413, 414, 416 | 3.5, 2.8, 2.4 s | 2, 2, 2 s |
| `TriPalHex104` | 3.0 s | 3 s |

`bench parallel 413 416 14 PLANS_104` (the same `searchParallel` call as the theorems): bit 415 gives
**2,628,124,094 nodes and 1,971,093,071 prunes**, equal to the C reference; bits 413, 414 and 416 give 17, 3 and
18 nodes as before. It ran at 17.0M nodes/s (load average 6 to 35). The build itself ran at 18.3M.

Axioms (`lake env lean AxiomReportHex104.lean`): `bitLengthClear415` depends on `[propext, Classical.choice,
Quot.sound, TriPal.hex104Bits415._native.native_decide.ax_1_1]`, and `noTriPalindromeHex104` on the same three
plus one `native_decide.ax_1_1` for each of `hex104Bits413` to `hex104Bits416`. No `sorryAx`.
`git grep "by native_decide" -- 'lean/*.lean'` lists 16 theorems (twelve plus four hex 104 modules) and one doc
comment.

Hex 104 no longer exercises `chunkClear_compose`; `TriPalHex100` still does (six chunk theorems).

## 3. Throughput at the new split

Chunk-sized samples (`bench sample BITS PLANS DEPTH STRIDE SPLIT`), 32 threads:

| Sample | Nodes | Time | Nodes/s | Load average |
|---|---:|---:|---:|---|
| 503, depth 14, every 20th, split 21 | 4,094,706,272 | 302 s | 13.6M | 13 to 36 |
| 472, depth 10, every 8th, split 17 | 4,700,045,504 | 245 s | 19.2M | 32 to 36 |

The 80 sampled subtrees of bit length 503 average 51M nodes against 44M over its whole frontier, so subtree sizes
vary by at least 17%.

## 4. Projection for hex 118 to 126 (600,008,478,006 nodes)

Per-bit-length counts come from the completion records of the hex 118 to 128 runs (`completions.jsonl`, shards
summed); the per-hex totals equal docs/RESULTS.md. Unlike hex 104, each hex length has **two** large bit lengths
(for example 471 and 472 at hex 118). Chunk counts come from running the generator itself on each hex length's
run plans (scratch output, not committed). Wall time is total nodes over the rate, chunks one at a time on 32
threads, plus about 3 s per module.

| Hex | Bit lengths (chunks at 300 s) | Chunks | Small | Wall at 11M | Wall at 17M |
|---|---|---:|---:|---:|---:|
| 118 | 471 (6), 472 (11) | 17 | 2 | 1.33 h | 0.86 h |
| 119 | 476 (4) | 4 | 3 | 0.33 h | 0.21 h |
| 120 | 479 (2), 480 (7) | 9 | 2 | 0.64 h | 0.41 h |
| 121 | 483 (3), 484 (3) | 6 | 2 | 0.43 h | 0.28 h |
| 122 | 487 (10), 488 (7) | 17 | 2 | 1.32 h | 0.85 h |
| 123 | 491 (10), 492 (11) | 21 | 2 | 1.71 h | 1.11 h |
| 124 | 495 (19), 496 (17) | 36 | 2 | 2.92 h | 1.89 h |
| 125 | 499 (18), 500 (21) | 39 | 2 | 3.17 h | 2.05 h |
| 126 | 503 (22), 504 (19) | 41 | 2 | 3.31 h | 2.14 h |
| **Total** | | **190** | **19** | **15.2 h** | **9.8 h** |

At target 300 s the largest expected chunk is 3.27e9 nodes (bit length 499): 297 s at 11M, about 190 s at 17M.
A chunk build would pass 1100 s only if it were 3.7 times its expected size at 11M, so the default target keeps
every chunk under 1100 s with room for imbalance and load. Frontier depths are 10 to 14, so splits are 17 to 21.

A 600 s target halves the module count (100 pieces, bit length 479 becomes one piece) at the same wall time, but
its largest chunk (about 6.6e9 nodes) would take 600 s at 11M, about 750 s with the 17% subtree imbalance at the
10.3M rate milestone 5 saw once under load, and 1100 s at 7M. Keep 300 s.

## Concerns

- **Two heavy bit lengths per hex length.** Milestone 5 said each hex length's nodes sit in one bit length; that
  holds for hex 104 and hex 119 only. Totals and wall times are unaffected, but the chunk counts above replace the
  milestone 5 figures.
- **Rate under load.** The two samples differ by 1.4 times and the box was shared; 11M remains the planning rate.
- **Not committed:** scratch generator output under `~/scratch/m6gen104`, `~/scratch/m6proj300` and
  `~/scratch/m6proj600`, and build logs `~/scratch/m6-build-*.log` in WSL.
