---
name: quant-factor-screener
description: Pick today's factor mix for elsie-quant: detect market regime, select regime-appropriate factors with semantic and value dedup, output target weights.
---

# Factor screener (elsie-quant)

Repository: `elsiewww/elsie-quant`. Code: `quantlab/screener.py`. Input: `state/factor_library.json` (from the miner). Output: `state/targets_YYYY-MM-DD.json`. Reply in Chinese.

## Steps
1. **Regime first.** `regime_series()` labels each day:
   - trend: SPY above its 200-day average → bull, else bear
   - volatility: VIX < 20 → calm, else volatile
   → one of `bull_calm`, `bull_volatile`, `bear_calm`, `bear_volatile`. State the regime and the inputs (SPY vs MA200, VIX) before anything else.
2. **Score factors in that regime.** For each library factor, use the rank ICs (every 21 days) observed in the same regime, only those whose 21-day window had closed by today (no look-ahead). Score = IC t-stat. If the regime has < 12 observations, fall back to all history and say so. Drop factors with score ≤ 0.
3. **Dedup, greedy from best score, max 4 factors.** Skip a factor if, versus any already chosen:
   - value corr (cross-sectional rank corr, last year) > 0.70, or
   - semantic similarity (TF-IDF cosine of family + hypothesis + tags) > 0.55, or
   - both semantic > 0.45 and value corr > 0.45.
   Report every skipped factor with its reason.
4. **Build the book.** Core sleeve: `screener.core_sleeve` (currently 70% SPY) scaled by the regime exposure. Factor sleeve: score-weighted average of factor percentile ranks over stocks already in the index; optional stock trend filter (`stock_trend_filter`, currently off); take the top 15; inverse 60-day volatility weights; cap 10% per name and 35% per sector; scale gross exposure by regime (bull_calm 100%, bull_volatile 80%, bear_calm 60%, bear_volatile 30%); anything not invested goes to BIL (T-bill ETF, `defensive_asset`). If no factor qualifies, the factor sleeve is 100% BIL.
5. Run: `python -m quantlab.screener` (today) or `--date YYYY-MM-DD`. Walk-forward check: `python -m quantlab.screener --backtest` (validation window, 6 bps cost per unit turnover), compared with SPY, equal-weight universe, and the no-BIL / no-trend-filter variants.
6. Tell Elsie: regime, chosen factors (validated / probation), dropped ones with reasons, top weights, exposure, and what changed since the last targets file.

## Rules
- Probation factors (failed validation) are watch-only by default (`screener.use_probation: false`): tracked and reported, zero weight.
- Don't hand-edit weights; change config/settings.json and say so.
