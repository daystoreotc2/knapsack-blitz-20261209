# Build log

- Read the brief: Python 3.13, stdin batch (`T`, then `N W` + weight/value
  lines), one exact optimum per line, ranked by least CPU time. Scaffolded
  with the local makefun kit `init` (ignored its outdated-kit download
  prompt, per instructions).
- Prototyped four exact solvers and cross-checked them on Pisinger-style
  families (uncorrelated, weak/strong/inverse/almost correlated, subset-sum,
  similar weights, spanner, duplicates) at n = 30..5000: packed SWAR DP by
  capacity, Pareto frontier, branch-and-bound, meet-in-the-middle.
  Cross-checking caught a phantom-weight bug in the first packed DP
  (candidate blocks below w received value v); fixed by adding v before
  shifting: `(dp + v·ones) << (w·K)`.
- Findings: plain B&B is fast on uncorrelated but explodes on strong/inverse;
  Pareto is the reverse; packed SWAR is the reliable fallback for strong
  (n=500: ~0.5 s vs B&B/Pareto timeouts); the subset-sum bitset and the
  affine `p < 0` sort reduction crush their families.
- Added core-problem reduction (reduced-cost fixing vs LP bound, greedy +
  swap lower bound): uncorrelated n=500 went 32 ms → ~1-2 ms. Exact adjacent
  order verification after the float ratio sort (bound validity). Node
  budget calibrated to fallback cost estimate; node-cost model grows with
  core size after measuring 0.6-2.6 µs/node across regimes.
- Added packed DP by value, MITM/Pareto fallbacks with memory caps (an
  uncapped Pareto run OOM-killed a benchmark on huge-weight strong n=100;
  now capped, with uncapped B&B as bounded-memory last resort), duplicate
  binary-splitting + weight-class caps, gcd scaling, equal-weight/value
  closed forms, and LP-bound-based block width for packed DP.
- Trimmed startup imports (lazy `collections`/`functools`).
- Verified: 600 brute-force small cases + 60 DP-reference medium cases,
  0 failures (`tests.py`). Grader-style run from a read-only copy with
  `python3 -P -s`, cwd `/`, twice byte-identical, exit 0.
- 2026-12-09 pipeline pass: docs rewritten for authorship accounting
  (solver code untouched), re-bundled with usage records, kit thinking
  checks re-verified before push.
