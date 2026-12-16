"""Rank every backtested strategy by month and year, against SPY.

Elsie 2026-12-16: "先回测看哪个策略越是赚，按照月度来 … 要么一把梭哈可以翻倍的，
要么以年为单位赚钱的". Reads the weekly equity curves the other backtests already
write (no new strategy rules here), takes month-end values, and reports from
START to the last full month:
  monthly / yearly returns, CAGR, max drawdown (on month ends), share of winning
  months and years, worst year, and how often a 12-month window doubled.
Two groups: aggressive (leveraged, aims to double) and steady (unlevered).

usage: python backtest/ranking/ranking.py  -> backtest/ranking/REPORT.md, ranking.json
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
START = "2010-01-01"   # all curves exist from here (books backtest starts 2010-01-04)

# name shown -> (file, column, group, live book key or None)
SERIES = {
    "SPY 买入持有": ("leverage", "SPY 买入持有", "基准", None),
    "QQQ 买入持有": ("leverage", "QQQ 买入持有", "稳健", None),
    "3倍 QQQ 一直持有（TQQQ）": ("leverage", "3倍 QQQ 一直持有（TQQQ）", "激进", None),
    "3倍 SPY 一直持有（UPRO）": ("leverage", "3倍 SPY 一直持有（UPRO）", "激进", None),
    "3倍 QQQ + 200 日线择时": ("leverage", "B 3倍 QQQ，QQQ 在 200 日线上，否则 BIL", "激进", "aggr"),
    "3倍 QQQ 波动率目标": ("leverage", "E 波动率目标：QQQ 杠杆=45%/近20日波动，最多3倍，趋势向上才持有", "激进", "aggr_vt"),
    "3倍 SPY + 200 日线择时": ("leverage", "A 3倍 SPY，SPY 在 200 日线上，否则 BIL", "激进", None),
    "3倍 QQQ 择时，VIX>30 降 1 倍": ("leverage", "D 同 B，VIX>30 时降到 1 倍", "激进", None),
    "3倍 QQQ 择时，跌破换 TLT": ("leverage", "F 同 B，跌破 200 日线时持有 TLT", "激进", None),
    "3倍 QQQ 10/200 均线交叉": ("leverage", "C 3倍 QQQ，10 日线在 200 日线上，否则 BIL", "激进", None),
    "小资金：SPY 档位 + 期权": ("books", "small", "稳健", "small"),
    "趋势 10/200 + BIL": ("books", "trend", "稳健", "trend"),
    "交易计划（AVGO/META/ORCL 多，指数反弹空）": ("books", "trader", "稳健", "trader"),
}


def load() -> pd.DataFrame:
    f = {"leverage": os.path.join(ROOT, "backtest", "leverage", "equity_weekly.csv"),
         "books": os.path.join(ROOT, "backtest", "books", "equity_weekly.csv")}
    raw = {k: pd.read_csv(v, index_col=0, parse_dates=True) for k, v in f.items()}
    cols = {n: raw[src][col] for n, (src, col, _, _) in SERIES.items()}
    w = pd.DataFrame(cols).sort_index()
    m = w.resample("ME").last()
    return m


def stats(eq: pd.Series, spy: pd.Series) -> dict:
    r = eq.pct_change().dropna()
    yrs = len(r) / 12
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    dd = float((eq / eq.cummax() - 1).min())
    y = eq.resample("YE").last()
    y = pd.concat([eq.iloc[:1], y]).pct_change().dropna()
    y.index = y.index.year
    y = y[~y.index.duplicated(keep="last")]
    roll = (eq / eq.shift(12) - 1).dropna()
    return {"cagr": cagr, "max_dd": dd, "win_months": float((r > 0).mean()),
            "win_years": float((y > 0).mean()), "worst_year": float(y.min()), "best_year": float(y.max()),
            "best_month": float(r.max()), "worst_month": float(r.min()),
            "p_double_12m": float((roll >= 1).mean()), "p_halve_12m": float((roll <= -0.5).mean()),
            "years": {int(k): float(v) for k, v in y.items()},
            "months": {f"{k:%Y-%m}": float(v) for k, v in r.items()},
            "x_start": float(eq.iloc[-1] / eq.iloc[0])}


def main():
    m = load()
    m = m[m.index >= pd.Timestamp(START) - pd.offsets.MonthEnd(1)]
    # keep full months only: drop the current (partial) month
    if m.index[-1].to_period("M") == pd.Timestamp.today().to_period("M"):
        m = m.iloc[:-1]
    m = m.dropna()
    first, last = m.index[0], m.index[-1]
    spy = m["SPY 买入持有"]
    res = {}
    for n, (_, _, grp, live) in SERIES.items():
        s = stats(m[n], spy)
        s.update({"group": grp, "live": live})
        res[n] = s
    spy_years = res["SPY 买入持有"]["years"]
    for n, s in res.items():
        s["years_beat_spy"] = float(np.mean([s["years"][k] > spy_years[k] for k in spy_years]))
    out = {"from": f"{first:%Y-%m-%d}", "to": f"{last:%Y-%m-%d}", "strategies": res}
    json.dump(out, open(os.path.join(HERE, "ranking.json"), "w"), ensure_ascii=False, indent=1)

    def pct(x):
        return f"{x * 100:+.1f}%"

    lines = [f"# 全部策略排名：按月、按年，对比 SPY\n",
             f"所有数字都从 **{first:%Y-%m-%d}** 的月末开始算，到 **{last:%Y-%m-%d}**（最后一个完整的月）。"
             "收益是策略回测（成交按次日价格、扣滑点和费用；3 倍 ETF 按和真实 TQQQ 校准过的合成），不是实盘。"
             "“实跑中”一栏是看板上每天跑的模拟账户用的同一套规则。\n"]
    for grp, title, key in [("激进", "激进型：要的是翻倍（都用 3 倍杠杆）", "p_double_12m"),
                            ("稳健", "稳健型：要的是每年都赚", "win_years")]:
        rows = sorted([(n, s) for n, s in res.items() if s["group"] == grp],
                      key=lambda x: -x[1]["cagr"])
        lines += [f"## {title}\n",
                  "| 名次 | 策略 | 实跑中 | 年化 | $5,000 变成 | 最大回撤 | 赚钱的月份 | 赚钱的年份 | 跑赢 SPY 的年份 | 最差一年 | 任意 12 个月翻倍的比例 | 任意 12 个月腰斩的比例 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for i, (n, s) in enumerate(rows, 1):
            lines.append(f"| {i} | {n} | {'是' if s['live'] else ''} | {pct(s['cagr'])} | ${5000 * s['x_start']:,.0f} | "
                         f"{pct(s['max_dd'])} | {s['win_months']:.0%} | {s['win_years']:.0%} | {s['years_beat_spy']:.0%} | "
                         f"{pct(s['worst_year'])} | {s['p_double_12m']:.0%} | {s['p_halve_12m']:.0%} |")
        b = res["SPY 买入持有"]
        lines.append(f"| — | SPY 买入持有（对比） |  | {pct(b['cagr'])} | ${5000 * b['x_start']:,.0f} | {pct(b['max_dd'])} | "
                     f"{b['win_months']:.0%} | {b['win_years']:.0%} | — | {pct(b['worst_year'])} | {b['p_double_12m']:.0%} | {b['p_halve_12m']:.0%} |\n")
    years = sorted(spy_years)
    lines += ["## 每年收益\n", "| 策略 | " + " | ".join(str(y) for y in years) + " |",
              "|---|" + "---|" * len(years)]
    for n, s in sorted(res.items(), key=lambda x: (x[1]["group"] != "基准", x[1]["group"], -x[1]["cagr"])):
        lines.append(f"| {n} | " + " | ".join(f"{s['years'][y] * 100:+.0f}%" for y in years) + " |")
    lines.append("\n每月收益在 ranking.json（看板“策略排名”一节可以选策略看每月）。")
    open(os.path.join(HERE, "REPORT.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
