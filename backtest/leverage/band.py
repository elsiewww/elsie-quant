"""Whipsaw filter for the aggressive book (3x QQQ above its 150-day line, else BIL).

2026 lost money mostly on whipsaws (exit 03-23, back in 04-09; out 11-06, in 11-12, out 11-16).
Test a hysteresis band: go in when QQQ > MA*(1+b), go out when QQQ < MA*(1-b), else keep the
last state; b in 0 / 1 / 2 / 3 / 5%. Also a 3-day confirmation variant.
Pick on the first half (2008-07..2017) by Sharpe; switch only if the second half (2018..) is
no worse than live (b=0) on both Sharpe and CAGR. Same model as leverage.py.

usage: python backtest/leverage/band.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
from leverage import START, SPLIT, run_weights, stats, synth  # noqa: E402
from quantlab.data import load_panel  # noqa: E402


def band_state(px, ma, b):
    out, st = [], False
    for x, m in zip(px.values, ma.values):
        if np.isnan(m):
            out.append(False); continue
        if x > m * (1 + b):
            st = True
        elif x < m * (1 - b):
            st = False
        out.append(st)
    return pd.Series(out, index=px.index)


def confirm_state(px, ma, k):
    above = (px > ma)
    out, st, run, last = [], False, 0, None
    for a in above.values:
        run = run + 1 if a == last else 1
        last = a
        if run >= k:
            st = bool(a)
        out.append(st)
    return pd.Series(out, index=px.index)


def main():
    p = load_panel(); c = p.close; r = c.pct_change(fill_method=None)
    cash = r["BIL"].fillna(0)
    R = pd.DataFrame({"BIL": cash, "Q3": synth(r["QQQ"], cash, 3)}).loc["2008-01-01":].fillna(0)
    q = c["QQQ"]; ma = q.rolling(150).mean()
    sigs = {f"band {b:.0%}": band_state(q, ma, b) for b in (0, 0.01, 0.02, 0.03, 0.05)}
    sigs.update({f"confirm {k}d": confirm_state(q, ma, k) for k in (2, 3, 5)})
    out = {}
    for n, up in sigs.items():
        up = up.reindex(R.index).fillna(False)
        w = pd.DataFrame({"BIL": (~up).astype(float), "Q3": up.astype(float)})
        d = run_weights(w, R).loc[START:]
        sw = int(up.loc[START:].astype(int).diff().abs().sum())
        out[n] = {"first": stats(d.loc[:SPLIT]), "second": stats(d.loc[SPLIT:]), "y2026": stats(d.loc["2026"]), "switches": sw}
    live = out["band 0%"]
    pick = max(out, key=lambda n: out[n]["first"]["sharpe"])
    switch = pick != "band 0%" and out[pick]["second"]["sharpe"] >= live["second"]["sharpe"] and out[pick]["second"]["cagr"] >= live["second"]["cagr"]
    f = lambda x: f"{x * 100:+.1f}%"
    L = ["# 激进账户的防来回止损（2026-12-18）", "",
         "现行：QQQ 收盘在 150 日线上方拿 3 倍 QQQ，否则 BIL。2026 年的亏损大多来自来回切换（03-23 卖、04-09 买回；11-06 卖、11-12 买、11-16 又卖）。"
         "测试两种过滤：带宽（高于均线 b 才进、低于均线 b 才出）和连续 k 天确认。前半段 2008-07 到 2017 定参数，后半段 2018 起夏普和年化都不比现行差才换。", "",
         "| 规则 | 切换次数 | 前半段年化 | 夏普 | 最大回撤 | 后半段年化 | 夏普 | 最大回撤 | 2026 年 |", "|---|---|---|---|---|---|---|---|---|"]
    for n, o in out.items():
        a, b, y = o["first"], o["second"], o["y2026"]
        mark = " (现行)" if n == "band 0%" else (" (前半段选中)" if n == pick else "")
        L.append(f"| {n}{mark} | {o['switches']} | {f(a['cagr'])} | {a['sharpe']:.2f} | {f(a['max_dd'])} | {f(b['cagr'])} | {b['sharpe']:.2f} | {f(b['max_dd'])} | {f(y['total'] if 'total' in y else y['cagr'])} |")
    L += ["", f"前半段选中：**{pick}**。" + ("后半段不比现行差，换（下一个交易日起）。" if switch else "不换，保留现行。"), "", "不是投资建议。"]
    open(os.path.join(HERE, "BAND.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump({"pick": pick, "switch": switch, "results": out}, open(os.path.join(HERE, "band.json"), "w"), indent=1)
    print("\n".join(L))


if __name__ == "__main__":
    main()
