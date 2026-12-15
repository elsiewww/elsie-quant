"""Aggressive small-account strategies with up to 3x leverage, tested before going live.

Leveraged ETFs (UPRO, TQQQ) only exist since 2009/2010, so the backtest builds them
from SPY / QQQ daily returns:
    r_3x = 3 * r_underlying - 2 * r_cash - 0.95% / 252      (fund fee + financing)
where r_cash is BIL's daily return. Signals are taken at the close and traded at the
next close (one-day lag), 5 bp per unit of weight changed.

Parameters are fixed in advance (200-day line, 20-day volatility); none are tuned on
the results. 2008-07..2017 is the first half, 2018..2026 the second half.

usage: python backtest/leverage/leverage.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from quantlab.data import load_panel  # noqa: E402

FEE = 0.0285   # 0.95% fund fee + 1.9%/yr extra drag found by checking against real TQQQ/UPRO (2009/2010-2026)
COST = 5e-4
START, SPLIT = "2008-07-01", "2018-01-01"


def synth(r, cash, L):
    return L * r - (L - 1) * cash - FEE / 252


def run_weights(w: pd.DataFrame, rets: pd.DataFrame) -> pd.Series:
    """w: target weights decided at the close of each day -> earn next day's return."""
    w = w.fillna(0)
    held = w.shift(1).fillna(0)
    turn = (w - w.shift(1).fillna(0)).abs().sum(axis=1).shift(1).fillna(0)
    return (held * rets[held.columns]).sum(axis=1) - turn * COST


def stats(r: pd.Series) -> dict:
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    m = (1 + r).resample("ME").prod() - 1
    dd = eq / eq.cummax() - 1
    return {
        "cagr": float(eq.iloc[-1] ** (1 / yrs) - 1),
        "vol": float(r.std() * np.sqrt(252)),
        "sharpe": float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0,
        "max_dd": float(dd.min()),
        "worst_month": float(m.min()),
        "best_month": float(m.max()),
        "median_month": float(m.median()),
        "months_ge_10pct": float((m >= 0.10).mean()),
        "months_le_m10pct": float((m <= -0.10).mean()),
        "x_final": float(eq.iloc[-1]),
    }


def ruin(r: pd.Series, n=4000, days=252, block=21, seed=7) -> dict:
    """Block bootstrap of one-year paths: odds of big losses and big wins in a year."""
    r = r.dropna().values
    rng = np.random.default_rng(seed)
    k = days // block
    starts = rng.integers(0, len(r) - block, size=(n, k))
    paths = np.stack([np.concatenate([r[s:s + block] for s in row]) for row in starts])
    eq = np.cumprod(1 + paths, axis=1)
    mdd = (eq / np.maximum.accumulate(eq, axis=1) - 1).min(axis=1)
    end = eq[:, -1] - 1
    return {"p_dd_50": float((mdd <= -0.5).mean()), "p_dd_80": float((mdd <= -0.8).mean()),
            "p_year_loss_50": float((end <= -0.5).mean()), "p_year_double": float((end >= 1.0).mean()),
            "p_year_ge_214": float((end >= 2.14).mean()), "median_year": float(np.median(end))}


def main():
    p = load_panel()
    c = p.close
    r = c.pct_change(fill_method=None)
    cash = r["BIL"].fillna(0)
    R = pd.DataFrame({
        "SPY": r["SPY"], "QQQ": r["QQQ"], "BIL": cash, "TLT": r["TLT"],
        "SPY2": synth(r["SPY"], cash, 2), "SPY3": synth(r["SPY"], cash, 3),
        "QQQ2": synth(r["QQQ"], cash, 2), "QQQ3": synth(r["QQQ"], cash, 3),
    }).loc["2008-01-01":].fillna(0)
    vix = c["^VIX"]
    spy_up = c["SPY"] > c["SPY"].rolling(200).mean()
    qqq_up = c["QQQ"] > c["QQQ"].rolling(200).mean()
    qqq_fast = c["QQQ"].rolling(10).mean() > c["QQQ"].rolling(200).mean()
    qvol = r["QQQ"].rolling(20).std() * np.sqrt(252)

    def W(**cols):
        return pd.DataFrame(cols, index=R.index).reindex(columns=R.columns).fillna(0)

    one = pd.Series(1.0, index=R.index)
    lev_vt = (0.45 / qvol).clip(0, 3).reindex(R.index)  # leverage on QQQ to aim at 45% vol
    S = {
        "SPY 买入持有": W(SPY=one),
        "QQQ 买入持有": W(QQQ=one),
        "3倍 SPY 一直持有（UPRO）": W(SPY3=one),
        "3倍 QQQ 一直持有（TQQQ）": W(QQQ3=one),
        "A 3倍 SPY，SPY 在 200 日线上，否则 BIL": W(SPY3=spy_up.astype(float), BIL=(~spy_up).astype(float)),
        "B 3倍 QQQ，QQQ 在 200 日线上，否则 BIL": W(QQQ3=qqq_up.astype(float), BIL=(~qqq_up).astype(float)),
        "C 3倍 QQQ，10 日线在 200 日线上，否则 BIL": W(QQQ3=qqq_fast.astype(float), BIL=(~qqq_fast).astype(float)),
        "D 同 B，VIX>30 时降到 1 倍": W(QQQ3=(qqq_up & (vix <= 30)).astype(float), QQQ=(qqq_up & (vix > 30)).astype(float),
                                   BIL=(~qqq_up).astype(float)),
        "E 波动率目标：QQQ 杠杆=45%/近20日波动，最多3倍，趋势向上才持有": None,
        "F 同 B，跌破 200 日线时持有 TLT": W(QQQ3=qqq_up.astype(float), TLT=(~qqq_up).astype(float)),
    }
    # E: fractional leverage split between QQQ3 and QQQ (linear in leverage), rest BIL
    lv = (lev_vt * qqq_up).fillna(0)
    w3 = ((lv - 1) / 2).clip(0, 1)
    w1 = lv.clip(0, 1) - w3
    S["E 波动率目标：QQQ 杠杆=45%/近20日波动，最多3倍，趋势向上才持有"] = W(QQQ3=w3, QQQ=w1, BIL=1 - w3 - w1)

    out = {}
    for name, w in S.items():
        d = run_weights(w, R).loc[START:]
        out[name] = {"all": stats(d), "first": stats(d.loc[:SPLIT]), "second": stats(d.loc[SPLIT:]),
                     "ruin": ruin(d), "last_weight": {k: round(float(v), 3) for k, v in w.iloc[-1].items() if v}}
        out[name]["_ret"] = d
    spy = out["SPY 买入持有"]
    for name, o in out.items():
        o["survives"] = bool(o["all"]["max_dd"] > -0.60 and o["first"]["cagr"] > spy["first"]["cagr"]
                             and o["second"]["cagr"] > spy["second"]["cagr"] and o["ruin"]["p_dd_80"] < 0.02)
    cands = [n for n, o in out.items() if o["survives"]]
    pick = max(cands, key=lambda n: out[n]["all"]["cagr"]) if cands else None

    # report
    def f(x):
        return f"{x * 100:+.1f}%"
    L = ["# 激进小资金策略回测（最多 3 倍杠杆）", "",
         f"区间 {START[:7]} 到 {R.index[-1].date()}，前半段到 2017 年底，后半段 2018 年起。3 倍 ETF 用 SPY / QQQ 日收益合成：3×日收益 − 2×现金收益 − 2.85% 年损耗（0.95% 基金费，加上和真实 TQQQ、UPRO 对照后多出的 1.9%：真实 TQQQ 2010 年起年化 36.4%，不加这 1.9% 的合成是 38.2%，日收益相关 0.999）。收盘出信号，次日收盘成交，每次调仓扣 5bp。参数（200 日线、20 日波动）事先定好，没有按结果调。", "",
         "| 策略 | 年化 | 最大回撤 | 夏普 | 最差月 | ≥+10% 的月份 | 前半段年化 | 后半段年化 | 一年内回撤超 50% 的概率 | 一年翻倍的概率 | 通过 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, o in out.items():
        a = o["all"]
        L.append(f"| {n} | {f(a['cagr'])} | {f(a['max_dd'])} | {a['sharpe']:.2f} | {f(a['worst_month'])} | "
                 f"{a['months_ge_10pct'] * 100:.0f}% | {f(o['first']['cagr'])} | {f(o['second']['cagr'])} | "
                 f"{o['ruin']['p_dd_50'] * 100:.0f}% | {o['ruin']['p_year_double'] * 100:.0f}% | {'✓' if o['survives'] else ''} |")
    L += ["", "“通过”= 最大回撤小于 60%，前后两段年化都跑赢 SPY，一年内回撤超 80% 的概率低于 2%（按 21 天一块重抽样 4,000 条一年路径）。", "",
          f"**选中：{pick}**（通过的里年化最高）。" if pick else "**没有策略通过。**", ""]
    if pick:
        o = out[pick]
        L += [f"- 平均每月：中位数 {f(o['all']['median_month'])}；≥+10% 的月份占 {o['all']['months_ge_10pct'] * 100:.0f}%，≤−10% 的月份占 {o['all']['months_le_m10pct'] * 100:.0f}%。",
              f"- 一年后收益中位数 {f(o['ruin']['median_year'])}；一年翻倍的概率 {o['ruin']['p_year_double'] * 100:.0f}%；一年赚到 214%（相当于每月 10%）的概率 {o['ruin']['p_year_ge_214'] * 100:.1f}%；一年亏一半的概率 {o['ruin']['p_year_loss_50'] * 100:.1f}%。",
              f"- $5,000 按回测从 {START[:4]} 年跑到现在会变成约 ${5000 * o['all']['x_final']:,.0f}（中间最深回撤 {f(o['all']['max_dd'])}）。", ""]
    open(os.path.join(HERE, "REPORT.md"), "w", encoding="utf-8").write("\n".join(L))
    json.dump({"pick": pick, "results": {n: {k: v for k, v in o.items() if k != "_ret"} for n, o in out.items()}},
              open(os.path.join(HERE, "results.json"), "w"), indent=1, ensure_ascii=False)
    eqs = pd.DataFrame({n: (1 + o["_ret"]).cumprod() for n, o in out.items()})
    eqs.resample("W").last().to_csv(os.path.join(HERE, "equity_weekly.csv"))
    print("\n".join(L))


if __name__ == "__main__":
    main()
