"""Classic rule backtests on indices and stocks, train 2020-2022 / validate 2023-2026.

Rules
  ma_cross     : long while SMA50 > SMA200 (Brock et al. 1992 style), else cash
  ma_cross_fast: long while EMA20 > EMA50
  rsi_div      : bullish RSI(14) divergence (price lower low over 20d, RSI higher low, RSI<40),
                 exit RSI>60, or after 15 days, or -6% stop
  rsi2_trend   : Connors RSI(2)<10 while above SMA200, exit close>SMA5 (improvement candidate)
  ma_rsi_combo : ma_cross filter + rsi_div entries only while in uptrend (improvement candidate)

Signals use the close of day t and trade at the open of t+1. 5 bps cost per side.
usage: python -m quantlab.rules_backtest
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from .data import ROOT, load_panel, load_settings
from .factors import _rsi

COST = 5 / 1e4


def _pos_from_state(cond: pd.Series) -> pd.Series:
    return cond.astype(float)


def rule_positions(c: pd.Series, name: str) -> pd.Series:
    df = pd.DataFrame({"c": c})
    rsi14 = _rsi(df[["c"]], 14)["c"]
    rsi2 = _rsi(df[["c"]], 2)["c"]
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    if name == "ma_cross":
        return _pos_from_state(sma50 > sma200)
    if name == "ma_cross_fast":
        return _pos_from_state(c.ewm(span=20).mean() > c.ewm(span=50).mean())
    if name in ("rsi_div", "ma_rsi_combo", "rsi2_trend"):
        low20 = c.rolling(20).min()
        if name == "rsi2_trend":
            entry = (rsi2 < 10) & (c > sma200)
            exit_ = c > c.rolling(5).mean()
            max_hold, stop = 10, -0.08
        else:
            prior_low_rsi = rsi14.shift(1).rolling(20).min()
            entry = (c <= low20) & (rsi14 > prior_low_rsi + 2) & (rsi14 < 40)
            if name == "ma_rsi_combo":
                entry &= c > sma200
            exit_ = rsi14 > 60
            max_hold, stop = 15, -0.06
        pos = np.zeros(len(c))
        inpos, entry_px, held = False, 0.0, 0
        for i in range(len(c)):
            if inpos:
                held += 1
                if exit_.iloc[i] or held >= max_hold or c.iloc[i] / entry_px - 1 <= stop:
                    inpos = False
            elif entry.iloc[i]:
                inpos, entry_px, held = True, c.iloc[i], 0
            pos[i] = 1.0 if inpos else 0.0
        return pd.Series(pos, index=c.index)
    raise ValueError(name)


def trades_from(pos: pd.Series, o: pd.Series) -> list[float]:
    """Round-trip returns, entering/exiting at next open."""
    p = pos.shift(1).fillna(0)  # position held from open of t
    chg = p.diff().fillna(p)
    out, entry = [], None
    for d, x in chg.items():
        if x > 0:
            entry = o[d]
        elif x < 0 and entry is not None:
            out.append(o[d] / entry - 1 - 2 * COST); entry = None
    return out


def evaluate_rule(c: pd.Series, o: pd.Series, name: str, start, end) -> dict:
    pos = rule_positions(c, name)
    # open-to-open daily returns, position decided on previous close
    r = o.pct_change().shift(-1)  # return from open t to open t+1
    held = pos.shift(1).fillna(0)
    turn = held.diff().abs().fillna(0)
    strat = (held * r - turn * COST).loc[start:end].dropna()
    bh = r.loc[start:end].dropna()
    pos_w = pos.loc[start:end]
    tr = trades_from(pos_w, o.loc[start:end])
    eq = (1 + strat).cumprod()
    wins = [x for x in tr if x > 0]
    losses = [x for x in tr if x <= 0]
    return {
        "trades": len(tr),
        "win_rate": len(wins) / len(tr) if tr else np.nan,
        "profit_factor": sum(wins) / -sum(losses) if losses and sum(losses) < 0 else np.nan,
        "cagr": eq.iloc[-1] ** (252 / len(eq)) - 1 if len(eq) else np.nan,
        "max_dd": (eq / eq.cummax() - 1).min() if len(eq) else np.nan,
        "exposure": held.loc[start:end].mean(),
        "bh_cagr": (1 + bh).prod() ** (252 / len(bh)) - 1 if len(bh) else np.nan,
    }


def main(symbols=None):
    s = load_settings()
    p = load_panel()
    symbols = symbols or ["SPY", "QQQ", "IWM", "SMH", "AAPL", "MSFT", "NVDA", "JPM", "XOM", "UNH"]
    rules = ["ma_cross", "ma_cross_fast", "rsi_div", "rsi2_trend", "ma_rsi_combo"]
    rows = []
    for sym in symbols:
        if sym not in p.close:
            continue
        c, o = p.close[sym].dropna(), p.open[sym].dropna()
        for rule in rules:
            for label, (a, b) in {"train": s["train"], "validate": s["validate"]}.items():
                rows.append({"symbol": sym, "rule": rule, "period": label, **evaluate_rule(c, o, rule, a, b)})
    df = pd.DataFrame(rows)
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    df.to_csv(os.path.join(ROOT, "reports", "rules_backtest.csv"), index=False)
    agg = df.groupby(["rule", "period"])[["trades", "win_rate", "profit_factor", "cagr", "max_dd", "bh_cagr"]].median()
    pd.set_option("display.width", 160)
    print(agg.round(3))
    return df


if __name__ == "__main__":
    main()
