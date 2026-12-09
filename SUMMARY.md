# Summary

## Brief contract

Python 3.13, standard library only, no network. Reads a batch from stdin:
first line `T`, then per case `N W` and `N` lines `weight value`. Writes one
line per case: the exact optimal total value within capacity `W`. Every
hidden case must be exact; passing entries are ranked by least CPU time over
repeated runs against a do-nothing control. Instance sizes are not stated
("small to large item counts and capacities"), so the solver is adaptive
across regimes. The brief mandates Python (not Node).

## Design

`main.py`, single file, stdlib only. Fast parse (`map(int, read().split())`,
stride slices per case). Per case, in order:

1. Filter non-positive / overweight items; take zero-weight positive items.
   Trivial all-fit, equal-weight (top-k values) and equal-value (smallest
   weights) closed forms. Gcd scaling of values and weights, attempted only
   when the minimum exceeds 1 so random instances pay nothing.
2. Affine detection `q·v = p·w + β` with exact integer arithmetic, sampled
   first so non-affine instances fail in O(1):
   - `p < 0` (inverse strongly correlated): for fixed cardinality the
     lightest subset is the k smallest weights, so sorting + prefix scan is
     exact. n=5000 in ~3 ms where B&B and Pareto both explode.
   - `β = 0, p > 0` (subset-sum/proportional): maximise taken weight with a
     Python big-int bitset (`bits |= bits << w`, periodic masking).
   - `p > 0, β ≠ 0` (strongly correlated): flagged so the B&B node budget
     shrinks; packed DP is the workhorse.
3. Core-problem reduction (Pisinger-style): sort by efficiency using
   `map(truediv)` + `sorted(key=list.__getitem__)` (C-speed), then verify
   adjacent order exactly with cross-multiplication map chains — float
   ratios can misorder near-equal ratios, which would invalidate the LP
   bound; on inversion, re-sort with an exact comparator. Greedy fill +
   1-1 swaps in a window around the break item give a lower bound; if it
   meets the floored LP bound, the case is certified optimal. Otherwise
   reduced-cost fixing (`|v_i·w_b − v_b·w_i| > (LP − lb)·w_b`) fixes items
   outside the core. This turned uncorrelated n=500 from ~32 ms (plain B&B)
   into ~1-2 ms, and weak/almost-strong n=5000 into ~5-12 ms.
4. Iterative branch-and-bound on the core: fractional-knapsack bound via
   prefix sums + `bisect_right`, forced-out skipping for items that cannot
   fit, take-all-remaining shortcut. The node budget is calibrated to the
   estimated fallback cost (node cost model grows with core size), so hard
   cores waste at most ~25% of the fallback time before switching.
5. Fallback on the core by estimated cost:
   - Packed SWAR DP by capacity: one big int, K bits per capacity block
     (K from the LP upper bound), guard-bit elementwise max. The candidate
     is `(dp + v·ones) << (w·K)` — blocks below w get 0, so no phantom
     weight (an early prototype with `(dp << wK) + v·ones` overestimated
     and was caught by cross-checking solvers). ~11 big-int ops per item,
     all in C.
   - Packed SWAR DP by value (min weight per value, INF sentinel) when the
     value dimension is much smaller.
   - Meet-in-the-middle (core ≤ 40) with Pareto-pruned halves.
   - Pareto-frontier DP with visit/frontier caps (memory guard); if no
     packed/MITM fallback is feasible and Pareto caps out, uncapped B&B
     (bounded memory) is the last resort.
   - Before packed DP, duplicate (w, v) pairs are binary-split and weight
     classes capped at `W // w` items when n is large relative to W.

## Alternatives considered

- Plain DP by capacity in Python loops: O(n·W) Python iterations, orders of
  magnitude slower than packed SWAR (strong n=500: seconds vs ~0.53 s).
- Plain B&B without core reduction: 10-30x slower on uncorrelated/weak.
- Martello–Toth bound: fewer nodes on some families but higher per-node
  cost; net slower in measurements, dropped.
- Pareto DP as primary: excellent on inverse-correlated, explodes on
  uncorrelated/strong; kept as capped fallback.
- Exact-weight DP storing max cardinality for affine `p > 0`: ~30% smaller
  blocks but expensive extraction scan; not worth the complexity/risk.
- `ctypes`/libc, multiprocessing, numpy: outside the stdlib-only spirit /
  CPU-time accounting; not used.

## Verification

`tests.py` (also run during development with larger counts):

- 600 random small cases (n ≤ 16) across 8 regimes — uncorrelated,
  strongly/inverse correlated, subset-sum, duplicates, huge values (1e9),
  gcd-scaled, equal weights, zero weights/values, zero capacity — checked
  against brute force; component solvers (packed-cap, packed-val, Pareto,
  MITM) checked against a reference DP on the same cases. 0 failures.
- 60 medium cases (n ≤ 120, 6 families) against reference DP. 0 failures.
- Cross-solver agreement on all benchmark regimes during prototyping
  (packed vs Pareto vs B&B vs MITM); this caught the phantom-weight bug.

## Benchmarks

See the README table. Highlights: uncorrelated n=5000 8.7 ms; inverse-strong
n=5000 2.8 ms; subset-sum n=5000 238 ms; strong n=500 526 ms (packed DP;
B&B/Pareto time out there); duplicate-heavy n=5000/W=5000 3.4 ms;
n=100000/W=2500 174 ms. Known hard regimes: strongly correlated or
similar-weights at n=5000 with W≈1.25M take tens of seconds in packed DP
(any exact Python solver is slow there; B&B node counts are astronomical),
and adversarial huge-weight strongly-correlated n=100 has no feasible
fallback — Pareto is capped to avoid OOM and uncapped B&B runs instead.

Startup: ~8 ms over bare `python3 -c pass` locally (imports trimmed;
`collections`/`functools` are lazy). Output is deterministic; repeated
grader-style runs are byte-identical.
