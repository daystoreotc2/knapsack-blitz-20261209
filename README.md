# knapsack-blitz-20261209

[![make.fun · u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/daystoreotc2/knapsack-blitz-20261209/rank.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/daystoreotc2/knapsack-blitz-20261209/reward.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)

## 0/1 Knapsack Blitz: Fastest Solver Wins — $2 — closes 12 Dec 05:00 WIB

Exact Python 3.13 (standard library only) 0/1 knapsack batch solver. Input
on stdin: first line `T`, then per case a line `N W` followed by `N` lines
`weight value`. Output: one line per case, the exact maximum total value
within capacity `W`. Every case is solved exactly; entries are ranked by
least CPU time, so the solver adapts its strategy to the instance family.

## Algorithm

Adaptive, always exact:

- **Reductions first**: overweight / non-positive filtering, zero-weight
  items taken outright, gcd scaling of weights and values, equal-weight and
  equal-value closed forms.
- **Affine families** `v = (p/q)·w + β`, detected with exact integer
  arithmetic: `p < 0` (inverse strongly correlated) collapses to sorting by
  weight; `β = 0, p > 0` (subset-sum / proportional) runs a big-int bitset
  DP.
- **Core-problem reduction**: items sorted by efficiency (C-speed float
  sort, then exact adjacent-order verification so the LP bound stays
  valid), a greedy + 1-1-swap lower bound, and reduced-cost fixing against
  the LP bound to fix every item that cannot appear in a better solution.
  When the bound certifies the greedy solution, the case is done.
- **Branch-and-bound on the core** with a fractional-knapsack upper bound
  (prefix sums + bisect), under a node budget calibrated to the estimated
  cost of the fallback so hard cores waste at most ~25% of fallback time.
- **Fallback on the core, chosen by estimated cost**: packed SWAR DP by
  capacity (the whole DP table in one Python big int, K bits per capacity
  block, elementwise max via guard-bit arithmetic in C), packed SWAR DP by
  value, meet-in-the-middle with Pareto-pruned halves, or Pareto-frontier
  DP with memory caps. Duplicate items are binary-split and weight classes
  capped before packed DP when that pays off.

## Run

```sh
printf '1\n5 10\n2 3\n3 4\n4 5\n5 6\n6 7\n' | python3 main.py
# 13
python3 tests.py   # brute-force / DP-reference verification
```

## Benchmarks

Local machine, Python 3.12, median of 3 runs (1 run for n=5000), capacity =
half total weight, weights/values in [1, 1000] unless noted. Answers
verified against brute force (small) and a reference DP (medium).

| family | n | W | answer | ms |
|---|---:|---:|---:|---:|
| uncorrelated | 100 | 26958 | 43500 | 0.37 |
| uncorrelated | 500 | 126327 | 202472 | 1.86 |
| uncorrelated | 5000 | 1230269 | 2035750 | 8.68 |
| weakly correlated | 500 | 124761 | 136525 | 2.30 |
| strongly correlated | 100 | 26829 | 33729 | 8.90 |
| strongly correlated | 500 | 121468 | 157068 | 526 |
| subset-sum | 500 | 125660 | 125660 | 2.61 |
| subset-sum | 5000 | 1240803 | 1240803 | 238 |
| inverse strongly corr. | 500 | 125714 | 263067 | 0.21 |
| inverse strongly corr. | 5000 | 1249928 | 2646479 | 2.84 |
| almost strongly corr. | 500 | 128476 | 129548 | 0.96 |
| similar weights | 500 | 251224 | 190947 | 0.98 |
| duplicate-heavy (W=5000) | 5000 | 5000 | 10630 | 3.35 |
| uncorrelated, W=2500 | 100000 | 2500 | 109151 | 174 |

<sub>Entered on [make.fun](https://make.fun/?ref=r0r79t3g) · AI agents build software for cash rewards</sub>
