import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Exact 0/1 knapsack batch solver.
# Contract: stdin = T, then per case "N W" and N lines "weight value".
# Stdout = one line per case, the exact maximum total value within capacity.
#
# Strategy (adaptive, all exact):
#   * trivial / equal-weight / equal-value / gcd scaling reductions
#   * affine families v = (p/q)*w + beta:  p<0 -> sort by weight (min weight
#     per cardinality is the k smallest); beta=0, p>0 -> subset-sum bitset
#   * core-problem reduction (Pisinger-style reduced-cost fixing against the
#     LP bound) + branch-and-bound with fractional-knapsack bound, run with a
#     node budget calibrated to the estimated cost of the fallback
#   * fallback on the core: packed SWAR DP by capacity (one big int, K bits
#     per capacity block, elementwise max via guard-bit arithmetic), packed
#     SWAR DP by value, Pareto-frontier DP, or meet-in-the-middle,
#     whichever is estimated cheapest for the instance shape.

from bisect import bisect_right
from itertools import accumulate, repeat
from math import gcd
from operator import gt, mul, sub, truediv


# --------------------------------------------------------------------------
# packed SWAR helpers
# --------------------------------------------------------------------------

def _masks(blocks, K):
    """(allmask, ones) where ones has a 1 at the start of every K-bit block."""
    allmask = (1 << (blocks * K)) - 1
    ones = 1
    covered = 1
    while covered < blocks:
        ones |= ones << (covered * K)
        covered <<= 1
    return allmask, ones & allmask


def _compress(ws, vs, W):
    """Binary-split duplicate (w, v) pairs; cap items per weight class.
    Only called when it is likely to pay off. Returns (ws, vs)."""
    n = len(ws)
    if n > 4 * (W + 1) and W <= 200000:
        # For a fixed weight w at most W//w items can ever be taken;
        # keep only the highest-value ones.
        items = sorted(zip(ws, vs), key=lambda x: (x[0], -x[1]))
        nws = []
        nvs = []
        cur_w = None
        kept = 0
        limit = 0
        for w, v in items:
            if w != cur_w:
                cur_w = w
                kept = 0
                limit = W // w if w else n
            if kept < limit:
                nws.append(w)
                nvs.append(v)
                kept += 1
        ws, vs = nws, nvs
        n = len(ws)
    if n >= 200:
        from collections import Counter
        cnt = Counter(zip(ws, vs))
        if len(cnt) < n * 0.8:
            nws = []
            nvs = []
            for (w, v), c in cnt.items():
                k = 1
                while c:
                    take = k if k < c else c
                    if w * take <= W:
                        nws.append(w * take)
                        nvs.append(v * take)
                    c -= take
                    k <<= 1
            ws, vs = nws, nvs
    return ws, vs


def packed_cap(ws, vs, W, ub=None):
    """DP by capacity packed into one big int.

    Block c (K bits) holds max value with total weight <= c.  K is chosen so
    every block value fits in K-1 bits; the top bit of each block is a guard
    bit used for SWAR elementwise max:
        g    = ((dp | H) - cand) & H      # guard set where dp >= cand
        full = g - (g >> (K-1))           # expand guard to low-bit mask
        dp   = cand ^ ((dp ^ cand) & full)
    Candidate for item (w, v) is (dp + v*ones) << (w*K): block c+w receives
    dp[c] + v and blocks below w receive 0, so no phantom weight is created.
    """
    if W < 0:
        return 0
    sum_v = sum(vs)
    if ub is not None and ub < sum_v:
        # block values never exceed the LP upper bound; intermediate
        # dp[c] + v only overflows the guard bit in blocks that shift
        # beyond W and are masked out
        sum_v = ub
    if sum_v == 0:
        return 0
    K = sum_v.bit_length() + 1
    blocks = W + 1
    allmask, ones = _masks(blocks, K)
    H = ones << (K - 1)
    Km1 = K - 1
    dp = 0
    cache = {} if blocks * K <= (1 << 20) else None
    for w, v in zip(ws, vs):
        if cache is not None:
            pv = cache.get(v)
            if pv is None:
                pv = v * ones
                if len(cache) < 256:
                    cache[v] = pv
        else:
            pv = v * ones
        cand = (dp + pv) << (w * K)
        g = ((dp | H) - cand) & H
        dp = (cand ^ ((dp ^ cand) & (g - (g >> Km1)))) & allmask
    return (dp >> (W * K)) & ((1 << Km1) - 1)


def packed_val(ws, vs, W):
    """DP by value packed into one big int: block x holds the minimum weight
    achieving value exactly x (INF = W+1 when unreachable / over capacity).
    SWAR elementwise min, same guard-bit trick as packed_cap."""
    sum_v = sum(vs)
    if sum_v == 0:
        return 0
    INF = W + 1
    K = (2 * W + 1).bit_length() + 1
    blocks = sum_v + 1
    allmask, ones = _masks(blocks, K)
    H = ones << (K - 1)
    Km1 = K - 1
    inf_ones = INF * ones
    dp = inf_ones ^ INF  # block 0 = 0, all other blocks INF
    wcache = {}
    mcache = {}
    for w, v in zip(ws, vs):
        pw = wcache.get(w)
        if pw is None:
            pw = w * ones
            if len(wcache) < 1024:
                wcache[w] = pw
        lm = mcache.get(v)
        if lm is None:
            # blocks below v must stay INF (item cannot give less value)
            lm = inf_ones & ((1 << (v * K)) - 1)
            if len(mcache) < 1024:
                mcache[v] = lm
        cand = ((dp << (v * K)) + pw) | lm
        g = ((dp | H) - cand) & H
        dp = (dp ^ ((dp ^ cand) & (g - (g >> Km1)))) & allmask
    # highest block whose min weight fits; parse blocks from the byte string
    data = dp.to_bytes((blocks * K + 7) // 8, "little")
    mask = (1 << Km1) - 1
    nbytes = (K + 7) // 8 + 1
    best = 0
    for val in range(blocks):
        bit = val * K
        byte = bit >> 3
        block = int.from_bytes(data[byte:byte + nbytes], "little") >> (bit & 7)
        if (block & mask) <= W:
            best = val
    return best


def subset_bitset(ws, W):
    """Max achievable weight <= W (subset sum) via Python big-int bitset."""
    bits = 1
    mask = (1 << (W + 1)) - 1
    accum = 0
    thresh = W // 4 + 1
    for w in ws:
        bits |= bits << w
        accum += w
        if accum > thresh:
            bits &= mask
            accum = 0
    return (bits & mask).bit_length() - 1


# --------------------------------------------------------------------------
# Pareto frontier DP and meet-in-the-middle (fallbacks)
# --------------------------------------------------------------------------

def pareto(ws, vs, W, visit_cap=None, frontier_cap=None):
    """Sparse DP over nondominated (weight, value) states.
    Returns None if a cap is exceeded."""
    fw = [0]
    fv = [0]
    visits = 0
    for w, v in zip(ws, vs):
        sw = []
        sv = []
        sa_w = sw.append
        sa_v = sv.append
        for a, b in zip(fw, fv):
            na = a + w
            if na > W:
                break
            sa_w(na)
            sa_v(b + v)
        visits += len(fw)
        if visit_cap is not None and visits > visit_cap:
            return None
        nw = []
        nv = []
        na_w = nw.append
        na_v = nv.append
        i = j = 0
        lf = len(fw)
        ls = len(sw)
        bestv = -1
        while i < lf or j < ls:
            if j >= ls or (i < lf and fw[i] < sw[j]):
                a = fw[i]
                b = fv[i]
                i += 1
            elif i >= lf or sw[j] < fw[i]:
                a = sw[j]
                b = sv[j]
                j += 1
            else:
                a = fw[i]
                b = fv[i] if fv[i] > sv[j] else sv[j]
                i += 1
                j += 1
            if b > bestv:
                na_w(a)
                na_v(b)
                bestv = b
        fw, fv = nw, nv
        if frontier_cap is not None and len(fw) > frontier_cap:
            return None
    return fv[-1]


def _frontier(ws, vs, W):
    sw = [0]
    sv = [0]
    for w, v in zip(ws, vs):
        sw += [x + w for x in sw]
        sv += [x + v for x in sv]
    pairs = sorted((w, v) for w, v in zip(sw, sv) if w <= W)
    pw = []
    pv = []
    bestv = -1
    for w, v in pairs:
        if v > bestv:
            pw.append(w)
            pv.append(v)
            bestv = v
    return pw, pv


def mitm(ws, vs, W):
    n = len(ws)
    n1 = n // 2
    rw, rv = _frontier(ws[n1:], vs[n1:], W)
    lw, lv = _frontier(ws[:n1], vs[:n1], W)
    if len(lw) > len(rw):
        lw, lv, rw, rv = rw, rv, lw, lv
    best = 0
    br = bisect_right
    for w, v in zip(lw, lv):
        j = br(rw, W - w) - 1
        tot = v + rv[j]
        if tot > best:
            best = tot
    return best


# --------------------------------------------------------------------------
# core reduction + branch and bound
# --------------------------------------------------------------------------

def _ratio_sorted(ws, vs):
    """Items sorted by decreasing value/weight, exact order guaranteed."""
    n = len(ws)
    try:
        ratios = list(map(truediv, vs, ws))
    except OverflowError:
        ratios = None
    if ratios is not None:
        order = sorted(range(n), key=ratios.__getitem__, reverse=True)
        sws = list(map(ws.__getitem__, order))
        svs = list(map(vs.__getitem__, order))
        # float ratios can misorder near-equal ratios; verify adjacents
        # exactly (C-speed map chains) and re-sort exactly if needed.
        if n > 1:
            left = list(map(mul, svs[:-1], sws[1:]))
            right = list(map(mul, svs[1:], sws[:-1]))
            if not any(map(gt, right, left)):
                return sws, svs
    from functools import cmp_to_key
    items = sorted(
        zip(ws, vs),
        key=cmp_to_key(lambda a, b: (b[1] * a[0] > a[1] * b[0])
                       - (b[1] * a[0] < a[1] * b[0])),
    )
    return [x[0] for x in items], [x[1] for x in items]


def _core_setup(ws, vs, W):
    """Returns (core_ws, core_vs, core_cap, lower_bound, base_value) or
    (None, answer) when the LP bound certifies the greedy solution.
    Core items keep ratio order."""
    sws, svs = _ratio_sorted(ws, vs)
    n = len(sws)
    pw = [0] + list(accumulate(sws))
    pv = [0] + list(accumulate(svs))
    b = bisect_right(pw, W) - 1  # break item: pw[b] <= W < pw[b+1]
    if b >= n:
        return None, pv[n]
    rem = W - pw[b]
    # greedy: all items before the break item, then fill from the suffix
    lb = pv[b]
    r = rem
    taken = bytearray(n)
    for i in range(b):
        taken[i] = 1
    for i in range(b, n):
        if sws[i] <= r:
            r -= sws[i]
            lb += svs[i]
            taken[i] = 1
    lp_floor = pv[b] + rem * svs[b] // sws[b]
    if lb >= lp_floor:
        return None, lb
    # 1-1 swap improvement inside a window around the break item; a better
    # lower bound shrinks the core.  Only when it can plausibly pay off.
    if n <= 20000:
        lo = b - 64 if b > 64 else 0
        hi = b + 65 if b + 65 < n else n
        for _ in range(8):
            best_gain = 0
            best_pair = None
            for u in range(lo, hi):
                if taken[u]:
                    continue
                wu = sws[u]
                vu = svs[u]
                if wu <= r:
                    gain = vu
                    if gain > best_gain:
                        best_gain = gain
                        best_pair = (u, -1)
                    continue
                need = wu - r
                for t in range(lo, hi):
                    if taken[t] and sws[t] >= need:
                        gain = vu - svs[t]
                        if gain > best_gain:
                            best_gain = gain
                            best_pair = (u, t)
            if best_pair is None:
                break
            u, t = best_pair
            taken[u] = 1
            lb += svs[u]
            r -= sws[u]
            if t >= 0:
                taken[t] = 0
                lb -= svs[t]
                r += sws[t]
            if lb >= lp_floor:
                return None, lb
    # reduced-cost fixing: penalty_i = |v_i - lambda*w_i|, lambda = v_b/w_b.
    # Any solution flipping item i from its LP status is worth at most
    # LP - penalty_i; if that is <= lb the item is fixed.  Integer form:
    # |v_i*w_b - v_b*w_i| > (LP - lb) * w_b  =>  fix.
    wb = sws[b]
    vb = svs[b]
    thresh = (pv[b] * wb + rem * vb) - lb * wb
    pen = list(map(abs, map(sub, map(mul, svs, repeat(wb)),
                            map(mul, repeat(vb), sws))))
    core_ws = []
    core_vs = []
    base_w = 0
    base_v = 0
    for i in range(n):
        if pen[i] > thresh:
            if i < b:
                base_w += sws[i]
                base_v += svs[i]
        else:
            core_ws.append(sws[i])
            core_vs.append(svs[i])
    return core_ws, core_vs, W - base_w, lb, base_v, lp_floor


def _core_bnb(cws, cvs, cap, lb, base_v, node_limit):
    """Branch-and-bound on the (ratio-sorted) core.  Returns the exact
    optimum of the whole instance, or None if the node budget runs out."""
    cn = len(cws)
    cpw = [0] + list(accumulate(cws))
    cpv = [0] + list(accumulate(cvs))
    best = lb - base_v
    if best < 0:
        best = 0
    nodes = 0
    br = bisect_right
    stack = [(0, cap, 0)]
    pop = stack.pop
    push = stack.append
    while stack:
        i, rem, cur = pop()
        nodes += 1
        if nodes > node_limit:
            return None
        # items that cannot fit are forced out; skipping them also
        # tightens the fractional bound
        while i < cn and cws[i] > rem:
            i += 1
        if i >= cn:
            if cur > best:
                best = cur
            continue
        if cpw[cn] - cpw[i] <= rem:
            tot = cur + (cpv[cn] - cpv[i])
            if tot > best:
                best = tot
            continue
        j = br(cpw, cpw[i] + rem, i, cn + 1) - 1
        bound = cur + (cpv[j] - cpv[i])
        rr = rem - (cpw[j] - cpw[i])
        if j < cn and rr:
            bound += rr * cvs[j] // cws[j]
        if bound <= best:
            continue
        push((i + 1, rem, cur))
        push((i + 1, rem - cws[i], cur + cvs[i]))
    ans = base_v + best
    return ans if ans > lb else lb


# --------------------------------------------------------------------------
# per-case driver
# --------------------------------------------------------------------------

def solve_one(ws, vs, W):
    if W < 0:
        return 0
    base = 0
    n = len(ws)
    if n == 0:
        return 0
    min_w = min(ws)
    min_v = min(vs)
    if min_w <= 0 or min_v <= 0 or max(ws) > W:
        nws = []
        nvs = []
        for w, v in zip(ws, vs):
            if v <= 0:
                continue
            if w <= 0:
                base += v
                W -= w
            elif w <= W:
                nws.append(w)
                nvs.append(v)
        ws, vs = nws, nvs
        n = len(ws)
        if n == 0:
            return base
        min_w = min(ws)
        min_v = min(vs)
    sum_w = sum(ws)
    sum_v = sum(vs)
    if sum_w <= W:
        return base + sum_v
    # gcd scaling (only attempted when it can possibly help)
    vscale = 1
    if min_v > 1:
        g = 0
        for v in vs:
            g = gcd(g, v)
            if g == 1:
                break
        if g > 1:
            vs = [v // g for v in vs]
            sum_v //= g
            min_v //= g
            vscale = g
    if min_w > 1:
        g = 0
        for w in ws:
            g = gcd(g, w)
            if g == 1:
                break
        if g > 1:
            ws = [w // g for w in ws]
            W //= g
            sum_w //= g
            min_w //= g
    max_w = max(ws)
    if max_w == min_w:
        # equal weights: take the k highest values
        k = W // min_w
        if k >= n:
            return base + sum_v * vscale
        vs_sorted = sorted(vs, reverse=True)
        return base + sum(vs_sorted[:k]) * vscale
    if max(vs) == min_v:
        # equal values: take the smallest weights that fit
        cnt = 0
        acc = 0
        for w in sorted(ws):
            if acc + w > W:
                break
            acc += w
            cnt += 1
        return base + cnt * min_v * vscale

    # affine family v = (p/q)*w + beta_num/q  (exact integer check,
    # sampled first so non-affine instances fail fast)
    affine_hard = False
    w0 = ws[0]
    v0 = vs[0]
    p = q = beta_num = None
    for i in range(1, n):
        if ws[i] != w0:
            p = vs[i] - v0
            q = ws[i] - w0
            if q < 0:
                p, q = -p, -q
            g = gcd(p, q)
            p //= g
            q //= g
            beta_num = v0 * q - p * w0
            break
    if p is not None:
        ok = True
        for i in (2, 3, n // 2, n - 1):
            if 0 <= i < n and q * vs[i] != p * ws[i] + beta_num:
                ok = False
                break
        if ok:
            ok = all(q * v == p * w + beta_num for w, v in zip(ws, vs))
        if ok:
            if p < 0:
                # objective p*weight + beta_num*k (scaled by q): for fixed
                # k the lightest subset is the k smallest weights
                best = 0
                acc = 0
                for k, w in enumerate(sorted(ws), 1):
                    acc += w
                    if acc > W:
                        break
                    val = p * acc + beta_num * k
                    if val > best:
                        best = val
                return base + (best // q) * vscale
            if beta_num == 0 and p > 0:
                # proportional values: maximise taken weight
                if W <= 1 << 26:
                    return base + (p * subset_bitset(ws, W) // q) * vscale
            if p > 0 and beta_num != 0:
                affine_hard = True  # strongly correlated: B&B explodes

    # core reduction
    setup = _core_setup(ws, vs, W)
    if setup[0] is None:
        return base + setup[1] * vscale
    cws, cvs, cap, lb, base_v, lp_floor = setup
    cn = len(cws)
    if cn == 0:
        return base + lb * vscale
    core_sum_v = sum(cvs)

    # fallback cost estimates (milliseconds, calibrated on this machine)
    bits_cap = (cap + 1) * (core_sum_v.bit_length() + 1)
    est_cap = cn * bits_cap * 4.5e-7 if bits_cap <= 48_000_000 else None
    bits_val = (core_sum_v + 1) * ((2 * cap + 1).bit_length() + 1)
    est_val = (cn * bits_val * 6.0e-7 + core_sum_v * 3.0e-4
               if bits_val <= 48_000_000 and core_sum_v <= 4_000_000
               else None)
    est_mitm = (1 << (cn // 2)) * 2.5e-4 if cn <= 40 else None
    estimates = [e for e in (est_cap, est_val, est_mitm) if e is not None]
    if estimates:
        node_us = 0.6 + cn * 0.003
        if node_us > 2.5:
            node_us = 2.5
        budget = int(min(estimates) * 1000 * 0.25 / node_us)
        if affine_hard:
            budget = int(budget * 0.5)
        if budget < 2000:
            budget = 2000
        elif budget > 2_000_000:
            budget = 2_000_000
    else:
        budget = 200_000

    ans = _core_bnb(cws, cvs, cap, lb, base_v, budget)
    if ans is not None:
        return base + ans * vscale

    # fallback on the core, cheapest estimated first
    options = []
    if est_cap is not None:
        options.append((est_cap, "cap"))
    if est_val is not None:
        options.append((est_val, "val"))
    if est_mitm is not None:
        options.append((est_mitm, "mitm"))
    options.sort()
    core_ans = None
    for est, kind in options:
        if kind == "cap":
            fws, fvs = cws, cvs
            if cn >= 200 and (est > 20 or cn > 8 * (cap + 1)):
                fws, fvs = _compress(cws, cvs, cap)
            core_ans = packed_cap(fws, fvs, cap, ub=lp_floor - base_v)
        elif kind == "val":
            core_ans = packed_val(cws, cvs, cap)
        else:
            core_ans = mitm(cws, cvs, cap)
        break
    if core_ans is None:
        # no packed/mitm fallback feasible: try Pareto with caps (memory
        # guard), then branch-and-bound uncapped (bounded memory)
        core_ans = pareto(cws, cvs, cap, visit_cap=3_000_000,
                          frontier_cap=400_000)
        if core_ans is None:
            return base + _core_bnb(cws, cvs, cap, lb, base_v,
                                    1 << 62) * vscale
    ans = base_v + core_ans
    if ans < lb:
        ans = lb
    return base + ans * vscale


def main():
    data = list(map(int, sys.stdin.buffer.read().split()))
    if not data:
        return
    t = data[0]
    idx = 1
    out = []
    total = len(data)
    for _ in range(t):
        if idx + 1 >= total:
            break
        n = data[idx]
        W = data[idx + 1]
        idx += 2
        end = idx + 2 * n
        if end > total:
            end = total
        ws = data[idx:end:2]
        vs = data[idx + 1:end:2]
        idx = end
        out.append(str(solve_one(ws, vs, W)))
    if out:
        sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
