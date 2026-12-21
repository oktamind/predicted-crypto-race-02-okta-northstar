"""Multi-window backtest for the Northstar momentum design.

Fetches Kraken hourly closes for the five traded pairs, then simulates
overlapping 24h races (start every 6h, splits of 3h + 21h to mimic the
21:15 UTC race start) and scores each with annualized MPPM(gamma=10).
Run: python3 backtest.py   (stdlib only, no keys)
"""

import json
import math
import statistics
import urllib.request

PAIRS = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD",
         "XRP-USD": "XRPUSD", "LINK-USD": "LINKUSD"}


def fetch_closes() -> dict[str, list[float]]:
    out = {}
    for sym, pair in PAIRS.items():
        req = urllib.request.Request(
            f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60",
            headers={"User-Agent": "okta-northstar-momentum/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            doc = json.loads(resp.read().decode())
        rows = [v for v in doc["result"].values() if isinstance(v, list)][0]
        out[sym] = [float(r[4]) for r in rows]
    n = min(len(v) for v in out.values())
    return {s: v[-n:] for s, v in out.items()}


def mppm(r1: float, r2: float, gamma: float = 10) -> float:
    g = [(1 + r) ** (1 - gamma) for r in (r1, r2)]
    return (365 / (1 - gamma)) * math.log(sum(g) / 2)


def simulate(closes, lookbacks=(14,), gross=0.40, thr=0.003,
             cost_bp=5, rebalance_h=6):
    syms = list(closes)
    n = len(next(iter(closes.values())))

    def signal(i, sym):
        c = closes[sym]
        votes = []
        for lb in lookbacks:
            mom = c[i] / c[i - lb] - 1
            votes.append(0.0 if abs(mom) < thr else (1.0 if mom > 0 else -1.0))
        rets = [math.log(c[j] / c[j - 1]) for j in range(i - 47, i + 1)]
        return sum(votes) / len(votes), statistics.pstdev(rets) or 0.01

    results = []
    for start in range(48, n - 24, 6):
        weights = {s: 0.0 for s in syms}
        equity, eq_split = 1.0, None
        for h in range(24):
            i = start + h
            if h % rebalance_h == 0:
                raw = {}
                for s in syms:
                    vote, vol = signal(i, s)
                    raw[s] = max(vote, 0.0) / (vol / 0.005)  # long/flat, cash-only venue
                total = sum(abs(v) for v in raw.values())
                target = {s: (gross * raw[s] / total if total else 0.0) for s in syms}
                turnover = sum(abs(target[s] - weights[s]) for s in syms)
                equity *= 1 - turnover * cost_bp / 10000
                weights = target
            equity *= 1 + sum(weights[s] * (closes[s][i + 1] / closes[s][i] - 1)
                              for s in syms)
            if h + 1 == 3:
                eq_split = equity
        results.append((mppm(eq_split - 1, equity / eq_split - 1), equity - 1))
    return results


def report(name, results):
    ms = [r[0] for r in results]
    rs = [r[1] for r in results]
    half = len(ms) // 2
    print(f"{name:48s} n={len(ms)} meanMPPM={statistics.mean(ms):.3f} "
          f"(halves {statistics.mean(ms[:half]):.3f}/{statistics.mean(ms[half:]):.3f}) "
          f"med={statistics.median(ms):.3f} pct>0={sum(m > 0 for m in ms)/len(ms)*100:.1f} "
          f"meanRet%={statistics.mean(rs)*100:.3f} worst%={min(rs)*100:.2f}")


if __name__ == "__main__":
    closes = fetch_closes()
    print("bars:", len(next(iter(closes.values()))))
    for gross in (0.25, 0.40, 0.60):
        report(f"mom14 long/flat gross={gross} rb=6h", simulate(closes, gross=gross))
    report("mom 8+14 long/flat gross=0.40", simulate(closes, lookbacks=(8, 14)))
    report("mom14 long/flat gross=0.40 cost=10bp", simulate(closes, cost_bp=10))
    report("mom14 long/flat gross=0.40 rb=1h", simulate(closes, rebalance_h=1))
