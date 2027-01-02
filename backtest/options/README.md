# Expiry-day doubling and straddle + stock

Report (Chinese): https://claude.ai/artifact/7XT4wVBkWBj9stmEr5XTdX

- `extract.py base|<year>` downloads prices, Cboe VIX1D/VIX9D, NVDA 2020-22 and SPY Nov 2026 chains, and DoltHub Friday chains (SPY + 8 stocks). Runs in the `options-data` workflow, one job per year.
- `lastday.py` buys an at-the-money option at the close one trading day before expiry and doubles the premium after each loss. Seconds to run.
- `straddle.py` rolls a 30-day straddle at real bid/ask three ways: bought with 100 shares, sold with 100 shares and cash for the strike, bought and delta-hedged daily.
- `voltrade.py` trades SPY volatility (long, hedged, capped short) monthly 2008-26 and next-day 2022-26, with doubling and next to a stock core.
- `shortvol.py` sells the SPY straddle with a daily stock hedge, on real quotes and in the model, and reshuffles the doubling results to see how much was luck.
- `combo.py` tests volatility as a position switch, and capped doubling on SPY itself, over other start days and one day late.
- `fills.py` compares filling the VIX and QQQ switches at the signal close and at the next open, 0-2 days late, with real UPRO/TQQQ since 2010.

Result of the combinations: no option leg adds return that holds up. The short hedged straddle earns 2-3% of premium a trade in the model, both periods, but -0.9% on real SPY quotes. The next-day condor with doubling won in every actual window and in 43% of reshuffled ones. Capped weekly doubling on SPY only wins for some start days. The VIX switch (3x SPY when VIX10 > RV10) falls from Sharpe 0.88 to 0.72, level with SPY, when traded a day late. The fill time matters as much: in 2026 the switch makes -8% filled at the signal close and +19% filled at the next open, nearly all from the 20-23 November gap, so one year says little.

Result: neither is worth trading. Doubling leaves a $5,000 account unable to fund the next bet within a year in 65-100% of starts. Bought straddles trail the stock on all 8 stocks; the SPY gain comes from March 2020. Sold straddles trail half stock, half T-bills.

Limits: SPY expiry-day prices are modelled from VIX1D and calibrated on 20 real days; no intraday entries; early assignment and tax ignored. Backtest only, not investment advice.
