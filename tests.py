"""Verification: brute force (small) and reference DP (medium)."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from main import solve_one, packed_cap, packed_val, pareto, mitm


def brute(ws, vs, W):
    best = 0
    for mask in range(1 << len(ws)):
        w = v = 0
        for i in range(len(ws)):
            if mask >> i & 1:
                w += ws[i]
                v += vs[i]
        if w <= W and v > best:
            best = v
    return best


def dp_ref(ws, vs, W):
    dp = [0] * (W + 1)
    for w, v in zip(ws, vs):
        for c in range(W, w - 1, -1):
            if dp[c - w] + v > dp[c]:
                dp[c] = dp[c - w] + v
    return dp[W]


def main():
    rng = random.Random(123)
    fails = 0
    for trial in range(600):
        n = rng.randint(0, 16)
        kind = trial % 8
        if kind == 0:
            ws = [rng.randint(0, 20) for _ in range(n)]
            vs = [rng.randint(0, 20) for _ in range(n)]
        elif kind == 1:
            ws = [rng.randint(1, 100) for _ in range(n)]
            vs = [w + rng.randint(0, 10) for w in ws]
        elif kind == 2:
            ws = [rng.randint(1, 100) for _ in range(n)]
            vs = [max(1, 150 - w) for w in ws]
        elif kind == 3:
            ws = [rng.randint(1, 50) for _ in range(n)]
            vs = list(ws)
        elif kind == 4:
            ws = [rng.choice([5, 10, 15]) for _ in range(n)]
            vs = [rng.choice([3, 7, 7, 20]) for _ in range(n)]
        elif kind == 5:
            ws = [rng.randint(1, 10**9) for _ in range(n)]
            vs = [rng.randint(1, 10**9) for _ in range(n)]
        elif kind == 6:
            ws = [rng.randint(1, 30) * 6 for _ in range(n)]
            vs = [rng.randint(1, 30) * 10 for _ in range(n)]
        else:
            ws = [10] * n
            vs = [rng.randint(1, 100) for _ in range(n)]
        W = rng.randint(0, sum(ws)) if ws else rng.randint(0, 10)
        exp = brute(ws, vs, W)
        got = solve_one(list(ws), list(vs), W)
        if got != exp:
            print("FAIL solve", kind, ws, vs, W, exp, got)
            fails += 1
        pws = [w for w, v in zip(ws, vs) if 0 < w <= W and v > 0]
        pvs = [v for w, v in zip(ws, vs) if 0 < w <= W and v > 0]
        if W <= 2000 and pws:
            e2 = dp_ref(pws, pvs, W)
            for name, fn in [("packed_cap", packed_cap),
                             ("packed_val", packed_val),
                             ("pareto", lambda a, b, c: pareto(a, b, c)),
                             ("mitm", mitm)]:
                r = fn(list(pws), list(pvs), W)
                if r != e2:
                    print("FAIL", name, pws, pvs, W, e2, r)
                    fails += 1
    for trial in range(60):
        n = rng.randint(20, 120)
        kind = trial % 6
        R = rng.choice([10, 100, 1000])
        ws = [rng.randint(1, R) for _ in range(n)]
        if kind == 0:
            vs = [rng.randint(1, R) for _ in range(n)]
        elif kind == 1:
            vs = [w + R // 10 for w in ws]
        elif kind == 2:
            vs = [R + R // 10 - w for w in ws]
        elif kind == 3:
            vs = [w + rng.randint(0, 5) for w in ws]
        elif kind == 4:
            vs = [max(1, w + rng.randint(-R // 10, R // 10)) for w in ws]
        else:
            vs = list(ws)
        W = sum(ws) // 2
        if W > 60000:
            continue
        exp = dp_ref(ws, vs, W)
        got = solve_one(list(ws), list(vs), W)
        if got != exp:
            print("FAIL medium", kind, n, R, W, exp, got)
            fails += 1
    print("fails =", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
