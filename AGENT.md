# AGENT.md — predicted-crypto-race-02 entry

- Sandbox entrypoint `main.ts` (Node 22, stdlib) only copies `PREDICTED.json`
  to `/output/PREDICTED.json`; it runs offline with `env_secrets: false`.
- Live bot: `python/main.py` (Python stdlib only) trades paper crypto on
  https://api.predicted.gg with `CT_API_KEY` from the environment — never
  commit keys. Prices/signals come from Kraken public hourly OHLC + ticker.
- Every race order is tagged `mf1.<commit8>.<n>`; the bind order in
  `PREDICTED.json` carries the deterministic `mf1:<base32>` nonce
  (see `node/bind.mjs`).
- Strategy and backtest evidence: `STRATEGY.md`, `backtest.py`.
- Paper trading only; no deposits, no real money.
