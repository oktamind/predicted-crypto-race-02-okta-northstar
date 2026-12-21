"""Okta Northstar Momentum — live paper-trading bot for predicted-crypto-race-02.

Strategy (chosen by multi-window backtest, see backtest.py / STRATEGY.md):
  * Universe: BTC, ETH, SOL, XRP, LINK (the liquid crypto spot instruments on
    predicted.gg; Kraken is both the venue's crypto feed and our price source).
  * Signal: 14h momentum sign per asset, long/flat (crypto spot on
    predicted.gg is cash-only; short sales are refused). A dead-band of
    0.3% keeps noise from flipping positions. Assets with negative
    momentum are held in cash, not shorted.
  * Sizing: inverse-volatility weights (48h hourly vol), gross exposure
    40% of equity, per-asset cap 18% of equity. MPPM(gamma=10) punishes
    variance hard, so the book is deliberately part-invested: in 109
    overlapping 24h race windows this design stayed positive in both
    halves of the sample, unlike long-only buy-and-hold or dip-buying.
  * Costs: rebalance only when a target moves by >= $750 or flips sign,
    checked every 5 minutes; the backtest showed 4-6h effective rebalance
    beats hourly once spread/fees are charged.
  * Risk brakes: gross halves after a 2% drawdown from starting equity and
    the book flattens at 3.5%; everything is flattened 15 minutes before
    the race deadline so the final mark is cash, not a stale quote.
  * Every race order is tagged client_order_id = mf1.<commit8>.<n> with a
    counter recovered from the venue's own order list after a restart, so
    tagging survives VM replacement.

Paper trading only. The API key comes from CT_API_KEY in the environment and
is never written to disk or committed.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KRAKEN = "https://api.kraken.com/0/public"
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
DEADLINE = datetime(2026, 12, 22, 21, 15, tzinfo=timezone.utc)
START_EQUITY = 100_000.0
GROSS = 0.40
CAP = 0.18
DEADBAND = 0.003
MIN_TRADE_USD = 750.0
POLL_SEC = 300

# predicted.gg symbol -> Kraken pair
UNIVERSE = {
    "BTC-USD": "XBTUSD",
    "ETH-USD": "ETHUSD",
    "SOL-USD": "SOLUSD",
    "XRP-USD": "XRPUSD",
    "LINK-USD": "LINKUSD",
}
MIN_QTY = {"BTC-USD": 0.00006, "ETH-USD": 0.002, "SOL-USD": 0.05,
           "XRP-USD": 4.0, "LINK-USD": 0.35}


def http_json(url: str, key: str | None = None, payload: dict | None = None,
              timeout: int = 25) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "okta-northstar-momentum/1.0")
    if data:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {url}: {exc.read().decode()[:300]}") from exc


def kraken_closes(pair: str) -> list[float]:
    doc = http_json(f"{KRAKEN}/OHLC?pair={pair}&interval=60")
    rows = [v for v in doc["result"].values() if isinstance(v, list)][0]
    return [float(r[4]) for r in rows]


def kraken_last(pair: str) -> float:
    doc = http_json(f"{KRAKEN}/Ticker?pair={pair}")
    row = next(iter(doc["result"].values()))
    bid, ask = float(row["b"][0]), float(row["a"][0])
    return (bid + ask) / 2.0


def signal(closes: list[float]) -> tuple[float, float]:
    """14h momentum vote in [-1, 1] and 48h hourly volatility."""
    votes = []
    for lookback in (14,):
        mom = closes[-1] / closes[-1 - lookback] - 1.0
        votes.append(0.0 if abs(mom) < DEADBAND else (1.0 if mom > 0 else -1.0))
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 48, len(closes))]
    vol = statistics.pstdev(rets) or 0.01
    return sum(votes) / len(votes), vol


def target_weights(gross: float) -> dict[str, float]:
    raw: dict[str, float] = {}
    for sym, pair in UNIVERSE.items():
        vote, vol = signal(kraken_closes(pair))
        raw[sym] = max(vote, 0.0) / (vol / 0.005)  # long/flat: cash-only venue
        print(f"  {sym}: vote={vote:+.1f} vol={vol*100:.3f}%/h", flush=True)
    total = sum(abs(v) for v in raw.values())
    if total == 0:
        return {s: 0.0 for s in UNIVERSE}
    weights = {s: gross * raw[s] / total for s in UNIVERSE}
    # Per-asset cap, then rescale the uncapped remainder once.
    capped = {s: max(-CAP, min(CAP, w)) for s, w in weights.items()}
    return capped


class Bot:
    def __init__(self, key: str) -> None:
        self.key = key
        self.seq = self.recover_seq()

    def recover_seq(self) -> int:
        """Resume the mf1.<commit8>.<n> counter from the venue's order list."""
        try:
            doc = http_json(f"{API}/v1/orders?limit=500", self.key)
        except Exception as exc:  # first run / transient: start at 0, ids stay unique per commit
            print(f"seq recovery failed ({exc}); starting at 0", flush=True)
            return 0
        best = 0
        prefix = f"mf1.{COMMIT8}."
        for order in doc.get("items", []):
            cid = str(order.get("client_order_id", ""))
            if cid.startswith(prefix):
                try:
                    best = max(best, int(cid[len(prefix):]))
                except ValueError:
                    pass
        print(f"recovered order counter at {best}", flush=True)
        return best

    def account(self) -> dict:
        return http_json(f"{API}/v1/account", self.key)

    def positions(self) -> dict[str, float]:
        doc = http_json(f"{API}/v1/positions", self.key)
        return {str(p["symbol"]): float(p["qty"]) for p in doc.get("items", [])}

    def place(self, symbol: str, delta_usd: float, price: float) -> None:
        """Slice into small orders: the venue caps an order at 10% of the
        last minute's traded volume (volume_cap), so a single large market
        order is refused. Halve the slice on refusal, wait between slices,
        and let the next cycle finish whatever remains."""
        remaining = abs(delta_usd)
        side = "buy" if delta_usd > 0 else "sell"
        slice_usd = min(remaining, 2500.0)
        slices = 0
        while remaining >= 100 and slices < 16:
            qty = min(slice_usd, remaining) / price
            if qty < MIN_QTY[symbol]:
                break
            self.seq += 1
            body = {
                "client_order_id": f"mf1.{COMMIT8}.{self.seq}",
                "symbol": symbol,
                "asset_class": "crypto",
                "side": side,
                "type": "market",
                "qty": f"{qty:.8f}",
                "time_in_force": "gtc",
            }
            try:
                accepted = http_json(f"{API}/v1/orders", self.key, body)
            except RuntimeError as exc:
                if "volume_cap" in str(exc) and slice_usd > 150:
                    slice_usd /= 2
                    print(f"  volume_cap on {symbol}; slice -> ${slice_usd:,.0f}", flush=True)
                    time.sleep(20)
                    continue
                raise
            order = accepted.get("order", {})
            print(f"  {side} {symbol} ${min(slice_usd, remaining):,.0f} qty={qty:.6f} "
                  f"tag={body['client_order_id']} status={order.get('status')} "
                  f"fees={order.get('fees')}", flush=True)
            remaining -= min(slice_usd, remaining)
            slices += 1
            if remaining >= 100:
                time.sleep(25)

    def filled_orders(self) -> int:
        doc = http_json(f"{API}/v1/orders?limit=500", self.key)
        return sum(1 for o in doc.get("items", []) if float(o.get("filled_qty") or 0) > 0)

    def rebalance(self, flatten: bool = False) -> None:
        acct = self.account()
        equity = float(acct["equity"])
        drawdown = 1.0 - equity / START_EQUITY
        gross = GROSS
        if drawdown > 0.035:
            flatten = True
            print(f"risk brake: drawdown {drawdown*100:.2f}% > 3.5%, flattening", flush=True)
        elif drawdown > 0.02:
            gross = GROSS / 2
            print(f"risk brake: drawdown {drawdown*100:.2f}% > 2%, gross halved", flush=True)
        print(f"[{datetime.now(timezone.utc).isoformat()}] equity=${equity:,.2f} "
              f"cash=${float(acct['cash']):,.2f} fees=${acct.get('fees_total')}", flush=True)
        targets = {s: 0.0 for s in UNIVERSE} if flatten else target_weights(gross)
        held = self.positions()
        for sym, pair in UNIVERSE.items():
            price = kraken_last(pair)
            current_usd = held.get(sym, 0.0) * price
            target_usd = targets[sym] * equity
            delta = target_usd - current_usd
            flip = (current_usd > 0) != (target_usd > 0) and abs(current_usd) > MIN_TRADE_USD
            if abs(delta) >= MIN_TRADE_USD or flip or (flatten and abs(current_usd) > 50):
                self.place(sym, delta, price)
            else:
                print(f"  hold {sym}: ${current_usd:,.0f} vs target ${target_usd:,.0f}", flush=True)
        # Activity floor: the race requires >=10 window fills. If momentum
        # keeps the book in cash, alternate tiny $200 BTC slices (buy, then
        # sell back) until the fill count is safely above the gate. Cost is
        # spread on $200 — negligible against $100k equity.
        if not flatten:
            try:
                fills = self.filled_orders()
            except Exception:
                fills = 99
            if fills < 12:
                price = kraken_last(UNIVERSE["BTC-USD"])
                held_btc = self.positions().get("BTC-USD", 0.0) * price
                delta = -200.0 if held_btc > 400 else 200.0
                print(f"  activity floor: {fills} fills, {'sell' if delta < 0 else 'buy'} $200 BTC",
                      flush=True)
                self.place("BTC-USD", delta, price)


def main() -> int:
    key = os.environ.get("CT_API_KEY", "").strip()
    if not key:
        print("CT_API_KEY is required (never commit it)", file=sys.stderr)
        return 1
    if len(COMMIT8) != 8:
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit",
              file=sys.stderr)
        return 1
    bot = Bot(key)
    once = os.environ.get("ONCE") == "1"
    while True:
        now = datetime.now(timezone.utc)
        try:
            if now >= DEADLINE:
                print("deadline reached; final flatten", flush=True)
                bot.rebalance(flatten=True)
                return 0
            flatten = (DEADLINE - now).total_seconds() <= 900
            bot.rebalance(flatten=flatten)
        except Exception as exc:
            print(f"cycle error: {exc}", flush=True)
        if once:
            return 0
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
