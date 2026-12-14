---
name: quant-paper-trader
description: Run elsie-quant's daily paper-trading loop (pre-market, open, intraday, close checklist) and enforce pre-trade compliance; use for daily runs, order checks or blocked-order questions.
---

# Paper trader + daily routine (elsie-quant)

Repository: `elsiewww/elsie-quant`. Code: `quantlab/trader.py`, `quantlab/daily_run.py`, workflow `.github/workflows/daily.yml` (runs Mon-Fri 21:30 UTC on GitHub Actions and commits `state/` + `reports/`). Reply in Chinese, with times in Elsie's time zone.

## Hard rule
Paper only. `config/settings.json` → `trader.mode` must stay `"paper"`; trader.py refuses anything else. Never connect a real broker, store broker keys, or place real orders without Elsie's explicit go-ahead in this conversation.

## Compliance: an order is BLOCKED (not sent) if any rule fails
unknown/no-price ticker · blacklisted · outside approved universe · stale price (> 4 days) · short sale when long_only · limit > 5% from last close · notional < $200 · notional > 1% of 20-day dollar ADV · > 40 orders/day · daily turnover > 50% of equity (first build from cash exempt) · KILL SWITCH: equity drawdown > 15% halts all buys · post-trade name weight > 10% · sector > 35% · gross exposure > 100% · total holdings > 100% of equity. Cash equivalents (BIL) are exempt from the name cap and from gross exposure.
Sells are processed before buys. Each block is written to `state/orders_YYYY-MM-DD.csv` with every violated rule.

## Daily checklist (send as a time-stamped checklist; Beijing times, US winter hours)
- **20:30 pre-market** (08:30 ET): pull latest `reports/daily_*.md`; regime; overnight futures/news on held names; pending orders in `state/pending_orders.json`; any kill-switch or drawdown warning.
- **22:30 open** (09:30 ET): pending orders fill at the open with a 1% limit; expired orders listed in `state/blotter.csv`.
- **00:30–03:00 intraday**: watch held names for > 2× ATR moves or news; no discretionary trades outside the system; note anything for the journal.
- **05:30 close** (after 16:00 ET, the Actions run): data refresh → miner (weekly) → screener → trader. Rebalance only on the first trading day of the month (horizon 21d); other days hold and only check risk.
- **After the run**: report equity, drawdown, fills, queued, blocked orders with reasons, and the regime change if any.

## Running by hand
```
pip install -r requirements.txt
python data/download_prices.py
python -m quantlab.daily_run --skip-download
```
Or trigger the `daily-paper-trading` workflow (workflow_dispatch) on GitHub.
