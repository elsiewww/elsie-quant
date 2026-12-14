# elsie-quant

Factor research and paper trading on US large caps (S&P 100 + index/sector ETFs), daily data from Yahoo Finance.

| Harness | Code | Job |
|---|---|---|
| miner | `quantlab/miner.py` | candidate factors from papers (`quantlab/factors.py`) enter the library only if they pass IC, IC t, hit ratio, turnover and novelty gates on 2020–2022 |
| screener | `quantlab/screener.py` | regime (SPY vs MA200 × VIX) → regime-conditional factor scores → semantic + value dedup → target weights |
| trader | `quantlab/trader.py` | paper account; every order goes through pre-trade compliance, non-compliant orders are blocked with reasons |

`quantlab/rules_backtest.py`: MA cross / RSI divergence rule backtests. `RESEARCH_NOTES.md`: papers and their reported returns. `skills/`: Claude skills for the three harnesses.

Train 2020–2022, validate 2023–2026. Paper trading only.

```
pip install -r requirements.txt
python data/download_prices.py
python -m quantlab.miner --combos
python -m quantlab.screener --backtest
python -m quantlab.rules_backtest
python -m quantlab.daily_run --skip-download
```
Automation: `.github/workflows/daily.yml` (Mon–Fri after the US close) and `research.yml` (manual).

## Dashboard and daily briefs

- `quantlab/market_snapshot.py` → `reports/market/snapshot.json`: Asia, Europe, yen carry, US futures, pre/post-market AI names (`market.yml`, pre-market / pre-close / evening on trading days).
- `dashboard/build.py` → `dashboard/data.json`; `dashboard/index.html` draws it (published as a Claude artifact after each run).
- Briefs live in `reports/briefs/YYYY-MM-DD-{premarket,preclose,postclose,evening}.md`, written by scheduled Claude sessions.
- `state/small_account.json` (optional, from the small-account plan) shows up on the dashboard when present.
