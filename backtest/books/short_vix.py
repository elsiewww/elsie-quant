"""Does a VIX filter improve the trading plan's short-the-rally rule? (BACKLOG #7)

Runs the live trader book (quantlab/books.py, same code) over 2010-2026, pairs every
short_rally exit with its entry, and reads VIX at the signal close (the day before the
entry fill). Thresholds are judged on train (2010-2022) expectancy per trade; the
validation window (2023-2026) is only reported.
"""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from quantlab import books as B  # noqa: E402
from quantlab.data import load_panel  # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))


def main():
    p = load_panel()
    ind = B.Ind(p)
    days = p.close.index[p.close.index >= "2010-01-04"]
    b = B.BOOKS["trader"]
    bk = {"key": "trader", "name": b["name"], "desc": "", "start_cash": b["cash"], "cash": float(b["cash"]),
          "pos": {}, "opt": None, "opt_pnl": 0.0, "orders": [], "hist": [], "trades": [], "last": None,
          "live_from": "2100-01-01"}
    for d in days:
        B.step(bk, p, ind, d)
    vix = p.close["^VIX"]
    idx = p.close.index
    open_, rows = {}, []
    for t in bk["trades"]:
        if t.get("tag") == "short_rally" and t.get("pnl") is None and t["side"] in ("SELL", "SHORT"):
            open_[t["ticker"]] = t
        elif t.get("pnl") is not None and t["ticker"] in open_:
            e = open_.pop(t["ticker"])
            fill = pd.Timestamp(e["date"])
            sig = idx[idx.get_loc(fill) - 1]
            rows.append({"entry": e["date"], "ticker": t["ticker"], "vix": float(vix.at[sig]), "pnl": t["pnl"],
                         "window": "train" if e["date"] <= "2022-12-31" else "validate"})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "short_rally_trades.csv"), index=False)
    lines = ["# 做空反弹：加 VIX 过滤有没有用（BACKLOG #7）", "",
             "用实跑的交易计划代码从 2010 跑到最新，把每笔“200 日线下方反弹到 20 日线失败”的做空和它的平仓配对，"
             "看信号那天收盘的 VIX。门槛只按训练期（2010–2022）每笔平均盈亏判断，验证期只看。", "",
             "| 只在这时做空 | 训练笔数 | 训练合计 | 训练每笔 | 训练胜率 | 验证笔数 | 验证合计 | 验证每笔 |",
             "|---|---|---|---|---|---|---|---|"]
    res = {}
    for lab, m in [("不过滤", lambda v: v >= 0), ("VIX ≥ 20", lambda v: v >= 20), ("VIX ≥ 25", lambda v: v >= 25),
                   ("VIX ≥ 30", lambda v: v >= 30), ("VIX < 20", lambda v: v < 20), ("VIX < 25", lambda v: v < 25)]:
        x = df[df.vix.map(m)]
        tr, va = x[x.window == "train"], x[x.window == "validate"]
        res[lab] = (len(tr), tr.pnl.sum(), tr.pnl.mean() if len(tr) else 0)
        lines.append(f"| {lab} | {len(tr)} | {tr.pnl.sum():+,.0f} | {tr.pnl.mean() if len(tr) else 0:+,.0f} | "
                     f"{(tr.pnl > 0).mean() if len(tr) else 0:.0%} | {len(va)} | {va.pnl.sum():+,.0f} | "
                     f"{va.pnl.mean() if len(va) else 0:+,.0f} |")
    good = [k for k, (n, s, m) in res.items() if k != "不过滤" and n >= 20 and m > 0]
    lines += ["", "结论：" + (f"训练期每笔为正（且至少 20 笔）的过滤：{', '.join(good)}，再看验证期决定上不上线。" if good else
                            "没有哪个 VIX 门槛能让训练期每笔变成正的（至少 20 笔）。加过滤救不回这条规则，不上线；"
                            "交易计划账户砍不砍在周复盘交给 Elsie。"), "", "回测，不是投资建议。"]
    open(os.path.join(OUT, "SHORT_VIX.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
