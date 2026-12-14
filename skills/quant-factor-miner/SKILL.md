---
name: quant-factor-miner
description: Mine and gate new stock factors from papers (arXiv, classic finance) into the elsie-quant factor library; use when asked to find, add, test or refresh factors.
---

# Factor miner (elsie-quant)

Repository: `elsiewww/elsie-quant`. Code: `quantlab/factors.py` (candidate zoo), `quantlab/miner.py` (gates), `config/settings.json` (thresholds). Reply to Elsie in Chinese.

## When to use
- Elsie asks to find new factors / alpha ideas, replicate a paper, or refresh the library.
- The weekly run found the library older than 7 days (daily_run reruns the miner automatically).

## Steps
1. **Collect ideas from papers.** Search arXiv (q-fin.PM, q-fin.ST, q-fin.TR) and classic journals with keyword combos: `momentum`, `reversal`, `low volatility`, `factor zoo`, `alpha mining LLM`, `RSI`, `MACD`, `trend factor`, `anomaly replication`. For each paper record: title + link, factor definition, market/period, reported excess return / IC / Sharpe. Append to `RESEARCH_NOTES.md`. Only keep ideas computable from daily OHLCV (no fundamentals unless a data source is added).
2. **Write the candidate** in `quantlab/factors.py` → `zoo()`: a `Candidate(name, family, hypothesis, source, fn, tags)`. `fn(panel)` must use only data up to date t (no `shift(-k)`). Write the hypothesis as one plain sentence: the screener uses it for semantic dedup.
3. **Run the miner**: `python data/download_prices.py` (if data is stale) then `python -m quantlab.miner --combos`.
4. **Gates (all on TRAIN window only (config `train`, now 2010-2022); 21-day forward returns sampled every 21 days; S&P 500 universe from config/universe.csv; a stock only counts from its index `date_added`, see `data.membership()`):**
   - |mean rank IC| ≥ 0.015 and IC t-stat ≥ 1.5
   - hit ratio (share of periods with IC > 0) ≥ 0.52
   - top-quintile turnover ≤ 0.60 per rebalance
   - novelty: |rank corr| with every factor already accepted ≤ 0.80 (stronger factors are tried first, so the better twin wins)
   Direction is set from the sign of the training IC. Every candidate is also tried sector-neutral (`_sn`). A candidate that fails ONLY turnover gets one EMA10-smoothed retry (`_ema10`); no further variants, to limit multiple testing.
5. **Validation status (2023-2026):** IC ≥ 0.005 with the same sign → `validated`; otherwise `probation`. Never retune thresholds or parameters on the validation window; if you change gates, say so and why.
6. **Report**: read `state/miner_log.csv` and `state/factor_library.json`. Tell Elsie which candidates entered, which were rejected and the exact failing gate, and train vs validation IC. Compare with the paper's reported number and flag big decay (McLean & Pontiff: ~58% post-publication decay is normal).
7. Commit `quantlab/factors.py`, `RESEARCH_NOTES.md`, `state/` on a branch and open a PR.

## Rules
- No look-ahead. Keep the membership mask on: without it the 2023-2026 result of amihud_21_sn was 28%/yr, with it 5.6%. Stocks that left the index are still missing, so state the remaining survivorship bias in any result.
- An empty library is a valid outcome (with 2020-2022 training it was empty; with 2010-2022 it holds ma_gap_50_ema10 and amihud_21). Report it; don't loosen gates to fill it without Elsie's say-so.
- Don't present a paper's headline number as achievable; always show our own replication next to it.
