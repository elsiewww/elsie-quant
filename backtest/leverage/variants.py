"""Variants of the live aggressive book (B: 3x QQQ above its 200-day line, else BIL).

Grid: leverage 2x / 3x, underlying QQQ / SPY / SOXX, trend line 150 / 200 days.
Pick on the first half (2008-07..2017) by Sharpe among those with max drawdown under 60%;
the second half (2018..) must not be worse than live B to switch. Same synthetic ETF
model, costs and one-day lag as leverage.py.

usage: python backtest/leverage/variants.py
"""
from __future__ import annotations

import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
from leverage import START, SPLIT, run_weights, stats, synth  # noqa: E402
from quantlab.data import load_panel  # noqa: E402

LIVE = "QQQ 3x MA200"


def main():
    p = load_panel()
    c = p.close
    r = c.pct_change(fill_method=None)
    cash = r["BIL"].fillna(0)
    unders = [u for u in ("QQQ", "SPY", "SOXX") if u in c.columns and c[u].loc[:"2008-01-31"].notna().any()]
    cols, sigs = {"BIL": cash}, {}
    for u in unders:
        for L in (2, 3):
            cols[f"{u}{L}"] = synth(r[u], cash, L)
    R = pd.DataFrame(cols).loc["2008-01-01":].fillna(0)
    out = {}
    for u in unders:
        for ma in (150, 200):
            up = (c[u] > c[u].rolling(ma).mean()).reindex(R.index).fillna(False)
            for L in (2, 3):
                w = pd.DataFrame(0.0, index=R.index, columns=R.columns)
                w[f"{u}{L}"] = up.astype(float)
                w["BIL"] = (~up).astype(float)
                d = run_weights(w, R).loc[START:]
                out[f"{u} {L}x MA{ma}"] = {"first": stats(d.loc[:SPLIT]), "second": stats(d.loc[SPLIT:]), "all": stats(d)}
    ok = {n: o for n, o in out.items() if o["first"]["max_dd"] > -0.60}
    pick = max(ok, key=lambda n: ok[n]["first"]["sharpe"]) if ok else LIVE
    live, cand = out[LIVE], out[pick]
    switch = pick != LIVE and cand["second"]["sharpe"] >= live["second"]["sharpe"] and cand["second"]["cagr"] >= live["second"]["cagr"]

    def f(x):
        return f"{x * 100:+.1f}%"
    L = ["# 激进账户变体（2026-12-17）", "",
         f"现行（{LIVE}）：3 倍 QQQ，QQQ 在 200 日线上，否则 BIL。比较标的 {' / '.join(unders)}、2 倍 / 3 倍、150 / 200 日线。"
         "合成杠杆 ETF、成本和一天滞后同 leverage.py。前半段 2008-07 到 2017 年底定参数（最大回撤小于 60% 里夏普最高），"
         "后半段 2018 年起夏普和年化都不比现行差才换。", "",
         "| 变体 | 前半段年化 | 前半段夏普 | 前半段最大回撤 | 后半段年化 | 后半段夏普 | 后半段最大回撤 |", "|---|---|---|---|---|---|---|"]
    for n, o in sorted(out.items(), key=lambda kv: -kv[1]["first"]["sharpe"]):
        a, b = o["first"], o["second"]
        mark = " (现行)" if n == LIVE else (" (前半段选中)" if n == pick else "")
        L.append(f"| {n}{mark} | {f(a['cagr'])} | {a['sharpe']:.2f} | {f(a['max_dd'])} | {f(b['cagr'])} | {b['sharpe']:.2f} | {f(b['max_dd'])} |")
    L += ["", f"前半段选中：**{pick}**。" + ("后半段不比现行差，换。" if switch else "不换，保留现行。"), "", "不是投资建议。"]
    open(os.path.join(HERE, "VARIANTS.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump({"pick": pick, "switch": switch, "results": out}, open(os.path.join(HERE, "variants.json"), "w"), indent=1)
    print("\n".join(L))


if __name__ == "__main__":
    main()
