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

## Paper trader and dashboard

`quantlab/books.py` runs several strategy books as paper accounts every US trading day (step added to `daily.yml`, after the factor trader):

| Book | Start | Rules |
|---|---|---|
| `trader` | $100,000 | Trading plan: long AVGO/META/ORCL on pullback-and-reclaim above the 50-day line (2 ATR stop, 3R target, exit below the 20-day line); short SPY/IWM failed rallies at the 20-day line below the 200-day line (2R target, 10 days max). 0.5% risk per trade, AI cluster ≤ 1.5%. |
| `small` | $6,000 | Robinhood plan: 90% core in B2 tiers (SPY/BIL by 200-day line and VIX), 10% options sleeve selling one $5-wide SPY put spread a month (~0.20 delta, ~35 DTE), priced with Black-Scholes on VIX plus skew; stops when the sleeve loses half. Fractional shares. |
| `trend` | $100,000 | SPY when the 10-day MA is above the 200-day MA, otherwise BIL. |
| factor | $100,000 | The existing screener account (`quantlab/trader.py`, `state/paper_account.json`). |

Mechanics: signal at the close, fill at the next open with 5 bp slippage and 1 bp commission, stops and targets from the day's high/low. State lives in `state/books/<book>.json` (cash, positions, queued orders, trade log, equity history); `state/books/summary.json` is the latest day. The first run replays from 2026-01-02; trades from 2026-12-15 on are live (`live: true`). `python -m quantlab.books --reset` replays from scratch. Paper only: no broker path.

- `dashboard/build.py` → `dashboard/data.json`; `dashboard/index.html` draws it (published as a Claude artifact).
- `quantlab/market_snapshot.py` / `market.yml` (manual only) and `reports/briefs/` are from the daily briefs, stopped on 2026-12-15.
