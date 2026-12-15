"""Factor evaluation: rank IC, hit ratio, turnover, quantile spread."""
from __future__ import annotations

import numpy as np
import pandas as pd


def forward_returns(close: pd.DataFrame, h: int) -> pd.DataFrame:
    return close.shift(-h) / close - 1


def rebalance_dates(index: pd.DatetimeIndex, h: int) -> pd.DatetimeIndex:
    return index[::h]


COST_BPS = 10.0   # per side, per trade; large-cap US stocks


def rank_ic_series(f: pd.DataFrame, fwd: pd.DataFrame, dates) -> pd.Series:
    f, fwd = f.loc[dates], fwd.loc[dates]
    fr = f.rank(axis=1)
    rr = fwd.where(f.notna()).rank(axis=1)
    fr = fr.where(rr.notna())
    ic = fr.corrwith(rr, axis=1, method="pearson")
    n = fr.notna().sum(axis=1)
    return ic[n >= 20].dropna()


def top_turnover(f: pd.DataFrame, dates, q: float = 0.2) -> float:
    """Average share of the top-quantile basket replaced at each rebalance."""
    prev, vals = None, []
    for d in dates:
        row = f.loc[d].dropna()
        if len(row) < 20:
            continue
        k = max(1, int(len(row) * q))
        top = set(row.nlargest(k).index)
        if prev is not None:
            vals.append(1 - len(top & prev) / k)
        prev = top
    return float(np.mean(vals)) if vals else np.nan


def quantile_spread(f: pd.DataFrame, fwd: pd.DataFrame, dates, q: float = 0.2) -> pd.Series:
    out = {}
    for d in dates:
        row, r = f.loc[d], fwd.loc[d]
        ok = row.notna() & r.notna()
        if ok.sum() < 20:
            continue
        row, r = row[ok], r[ok]
        k = max(1, int(len(row) * q))
        out[d] = r[row.nlargest(k).index].mean() - r[row.nsmallest(k).index].mean()
    return pd.Series(out)


def evaluate(f: pd.DataFrame, fwd: pd.DataFrame, dates, h: int) -> dict:
    ic = rank_ic_series(f, fwd, dates)
    if len(ic) < 10:
        return {"n": len(ic)}
    sp = quantile_spread(f, fwd, dates)
    per_year = 252 / h
    to = top_turnover(f, dates)
    # long-short spread after costs: both legs, in and out, COST_BPS each way
    net = sp - 4 * (0 if np.isnan(to) else to) * COST_BPS / 1e4
    return {
        "n": int(len(ic)),
        "ic_mean": float(ic.mean()),
        "ic_t": float(ic.mean() / ic.std() * np.sqrt(len(ic))),
        "icir_ann": float(ic.mean() / ic.std() * np.sqrt(per_year)),
        "hit_ratio": float((ic > 0).mean()),
        "turnover": to,
        "ls_ann_ret": float(sp.mean() * per_year),
        "ls_sharpe": float(sp.mean() / sp.std() * np.sqrt(per_year)) if sp.std() > 0 else np.nan,
        "ls_net_ann_ret": float(net.mean() * per_year),
        "ls_net_sharpe": float(net.mean() / net.std() * np.sqrt(per_year)) if net.std() > 0 else np.nan,
    }


def max_drawdown(equity: pd.Series) -> float:
    return float((equity / equity.cummax() - 1).min())


def perf_summary(daily_ret: pd.Series) -> dict:
    daily_ret = daily_ret.dropna()
    if daily_ret.empty:
        return {}
    eq = (1 + daily_ret).cumprod()
    yrs = len(daily_ret) / 252
    return {
        "cagr": float(eq.iloc[-1] ** (1 / yrs) - 1),
        "vol": float(daily_ret.std() * np.sqrt(252)),
        "sharpe": float(daily_ret.mean() / daily_ret.std() * np.sqrt(252)) if daily_ret.std() > 0 else np.nan,
        "max_dd": max_drawdown(eq),
        "total": float(eq.iloc[-1] - 1),
    }
