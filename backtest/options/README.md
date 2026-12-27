# Expiry-day doubling and straddle + stock

Report (Chinese): https://claude.ai/artifact/7XT4wVBkWBj9stmEr5XTdX

- `extract.py base|<year>` downloads prices, Cboe VIX1D/VIX9D, NVDA 2020-22 and SPY Nov 2026 chains, and DoltHub Friday chains (SPY + 8 stocks). Runs in the `options-data` workflow, one job per year.
- `lastday.py` buys an at-the-money option at the close one trading day before expiry and doubles the premium after each loss. Seconds to run.
- `straddle.py` rolls a 30-day straddle at real bid/ask three ways: bought with 100 shares, sold with 100 shares and cash for the strike, bought and delta-hedged daily.

Result: neither is worth trading. Doubling leaves a $5,000 account unable to fund the next bet within a year in 65-100% of starts. Bought straddles trail the stock on all 8 stocks; the SPY gain comes from March 2020. Sold straddles trail half stock, half T-bills.

Limits: SPY expiry-day prices are modelled from VIX1D and calibrated on 20 real days; no intraday entries; early assignment and tax ignored. Backtest only, not investment advice.
