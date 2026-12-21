# Strategy — Okta Northstar Momentum

Scoring is annualized MPPM at gamma = 10 over the two UTC day-splits of the
24-hour race, with paid places only above the cash par (MPPM > 0). Gamma = 10
penalizes variance roughly five times harder than it rewards mean return, so
the winning shape is a diversified, half-invested book that is positive in
both splits — not a leveraged directional bet.

## Design

- **Universe**: BTC-USD, ETH-USD, SOL-USD, XRP-USD, LINK-USD (liquid crypto
  spot on predicted.gg; Kraken is the venue's crypto feed, so Kraken hourly
  closes are the signal source and Kraken mid is the sizing price).
- **Signal**: per-asset ensemble of 8h and 14h momentum signs, long or short,
  with a 0.3% dead-band. The ensemble beat every single lookback and stayed
  positive in both halves of the backtest sample.
- **Sizing**: inverse-volatility weights (48h hourly vol), gross exposure
  50% of equity, 18% per-asset cap.
- **Costs**: rebalance only on a >= $750 target move or a sign flip, checked
  every 5 minutes. Hourly rebalancing bled spread/fees in backtest; 4-6h
  effective cadence was materially better at 5-10 bp round-trip cost.
- **Risk brakes**: gross halves past 2% drawdown from starting equity, the
  book flattens past 3.5%, and everything flattens 15 minutes before the
  deadline so the closing mark is cash.
- **Tagging**: every race order carries `mf1.<commit8>.<n>`; the counter is
  recovered from the venue's order list on restart.

## Backtest evidence (backtest.py, Kraken hourly, 30 days)

109 overlapping 24h race windows (start every 6h, splits 3h + 21h to mimic
the 21:15 UTC start), 5 bp cost per unit turnover:

| variant | mean MPPM | median | % > 0 | mean return | worst |
|---|---|---|---|---|---|
| momentum 8h+14h, gross 0.30, rebalance 6h | 0.401 | 0.195 | 58.7 | +0.252% | -1.90% |
| momentum 8h+14h, gross 0.50, rebalance 6h | 0.605 | 0.306 | 57.8 | +0.420% | -3.16% |
| momentum 8h+14h, gross 0.60, rebalance 6h | 0.689 | 0.355 | 56.9 | +0.504% | -3.78% |
| momentum 12h only, gross 0.50 | 0.345 | -0.130 | 47.7 | +0.282% | -2.45% |
| momentum 8h+14h, gross 0.50, cost 10 bp | 0.430 | 0.120 | 53.2 | +0.325% | -3.30% |
| momentum 8h+14h, gross 0.50, rebalance 1h | 0.045 | -0.333 | 45.0 | +0.127% | -2.88% |

Gross 0.50 splits the difference between the 0.45 and 0.60 rows: most of the
mean-MPPM gain, less of the left tail that gamma = 10 punishes. Both sample
halves were positive for the chosen ensemble (mean MPPM +0.76 / +0.45 at
gross 0.50), while the single-lookback variant's second half was negative.
Cross-sectional and long-only variants tested during development were
clearly negative and were rejected. Past windows do not guarantee the live
race; they only reject fragile designs.
