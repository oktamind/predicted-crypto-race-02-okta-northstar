# Strategy — Okta Northstar Momentum

Scoring is annualized MPPM at gamma = 10 over the two UTC day-splits of the
24-hour race, with paid places only above the cash par (MPPM > 0). Gamma = 10
penalizes variance roughly five times harder than it rewards mean return, so
the winning shape is a diversified, part-invested book that is positive in
both splits — not a leveraged directional bet. Crypto spot on predicted.gg
is cash-only (short sales are refused with `cash_only`), so the book is
long/flat: negative-momentum assets sit in cash.

## Design

- **Universe**: BTC-USD, ETH-USD, SOL-USD, XRP-USD, LINK-USD (liquid crypto
  spot on predicted.gg; Kraken is the venue's crypto feed, so Kraken hourly
  closes are the signal source and Kraken mid is the sizing price).
- **Signal**: per-asset 14h momentum sign with a 0.3% dead-band; long when
  positive, flat otherwise.
- **Sizing**: inverse-volatility weights (48h hourly vol), gross exposure
  40% of equity, 18% per-asset cap.
- **Costs**: rebalance only on a >= $750 target move or a sign flip, checked
  every 5 minutes. Hourly rebalancing bled spread/fees in backtest; 6h
  effective cadence was materially better at 5-10 bp cost.
- **Risk brakes**: gross halves past 2% drawdown from starting equity, the
  book flattens past 3.5%, and everything flattens 15 minutes before the
  deadline so the closing mark is cash.
- **Execution**: the venue caps an order at 10% of the last minute's traded
  volume, so orders are sliced (<= $2,500, halving on `volume_cap` refusals,
  spaced 25s) and finished over later cycles. Fees observed live: $0.
- **Activity floor**: the race requires >= 10 window fills; if momentum
  keeps the book in cash, the bot alternates tiny $200 BTC slices until the
  fill count clears the gate.
- **Tagging**: every race order carries `mf1.<commit8>.<n>`; the counter is
  recovered from the venue's order list on restart.

## Backtest evidence (backtest.py, Kraken hourly, 30 days)

109 overlapping 24h race windows (start every 6h, splits 3h + 21h to mimic
the 21:15 UTC start), 5 bp cost per unit turnover:

| variant | mean MPPM | halves | % > 0 | mean return | worst |
|---|---|---|---|---|---|
| momentum 14h long/flat, gross 0.25 | 0.105 | +0.112/+0.098 | 41.3 | +0.065% | -0.99% |
| momentum 14h long/flat, gross 0.40 | 0.154 | +0.166/+0.142 | 41.3 | +0.104% | -1.59% |
| momentum 14h long/flat, gross 0.60 | 0.202 | +0.221/+0.183 | 41.3 | +0.155% | -2.38% |
| momentum 8h+14h long/flat, gross 0.40 | 0.039 | -0.012/+0.090 | 33.0 | +0.042% | -1.63% |
| momentum 14h, gross 0.40, cost 10 bp | 0.080 | +0.091/+0.069 | 41.3 | +0.064% | -1.65% |
| momentum 14h, gross 0.40, rebalance 1h | -0.184 | -0.094/-0.273 | 33.0 | -0.074% | -2.03% |

Gross 0.40 keeps most of the mean-MPPM gain of 0.60 with a shallower left
tail. The chosen design is positive in both sample halves; dip-buying
(negative-momentum longs), cross-sectional and buy-and-hold variants tested
during development were clearly negative and were rejected. Past windows do
not guarantee the live race; they only reject fragile designs.
