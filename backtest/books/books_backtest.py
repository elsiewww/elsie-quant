"""Run the live paper-book rules (quantlab/books.py, same code) over 2010-2026.

Train 2010-2022, validate 2023-2026, each compared with SPY buy-and-hold over the
same days. Used for go-live criterion 4 (docs/PRD.md): a book's rules must also
have beaten SPY in the validation window. Writes backtest/books/REPORT.md.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from quantlab import books as B  # noqa: E402
from quantlab.data import load_panel  # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))
KEYS = sys.argv[1:] or ["trader", "small", "trend"]


def stats(s: pd.Series) -> dict:
    r = s.pct_change().dropna()
    yrs = len(r) / 252
    return {"cagr": (s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1, "mdd": float((s / s.cummax() - 1).min()),
            "sharpe": float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0}


def main(start="2010-01-04"):
    p = load_panel()
    ind = B.Ind(p)
    days = p.close.index[p.close.index >= start]
    rows, eq = [], {}
    for k in KEYS:
        b = B.BOOKS[k]
        bk = {"key": k, "name": b["name"], "desc": "", "start_cash": b["cash"], "cash": float(b["cash"]),
              "pos": {}, "opt": None, "opt_pnl": 0.0, "orders": [], "hist": [], "trades": [], "last": None,
              "live_from": "2100-01-01"}
        for d in days:
            B.step(bk, p, ind, d)
        s = pd.Series({pd.Timestamp(h["date"]): h["equity"] for h in bk["hist"]})
        eq[k] = s
        print(k, "done", len(bk["trades"]), "trades", flush=True)
        for name, a, z in [("train", "2010-01-01", "2022-12-31"), ("validate", "2023-01-01", "2026-12-31")]:
            x = s.loc[a:z]; spy = p.close["SPY"].loc[x.index]
            m, sm = stats(x), stats(spy)
            n = sum(1 for t in bk["trades"] if a <= t["date"] <= z)
            rows.append({"book": k, "window": name, "trades": n, "cagr": m["cagr"], "mdd": m["mdd"], "sharpe": m["sharpe"],
                         "spy_cagr": sm["cagr"], "spy_mdd": sm["mdd"], "spy_sharpe": sm["sharpe"],
                         "beats_spy": m["cagr"] >= sm["cagr"]})
    df = pd.DataFrame(rows)
    pd.DataFrame(eq).resample("W-FRI").last().to_csv(os.path.join(OUT, "equity_weekly.csv"))
    f = lambda v: f"{v:+.1%}"
    lines = ["| 账户 | 区间 | 成交 | 年化 | 最大回撤 | 夏普 | SPY 年化 | SPY 回撤 | SPY 夏普 | 收益跑赢 SPY |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in df.itertuples():
        lines.append(f"| {r.book} | {r.window} | {r.trades} | {f(r.cagr)} | {r.mdd:.1%} | {r.sharpe:.2f} | {f(r.spy_cagr)} | "
                     f"{r.spy_mdd:.1%} | {r.spy_sharpe:.2f} | {'是' if r.beats_spy else '否'} |")
    txt = ("# 模拟账户规则的长回测\n\n用 `quantlab/books.py` 里实跑的同一套代码，从 2010-01-04 跑到最新。训练期 2010–2022，验证期 2023–2026，"
           "各自和同期买入持有 SPY 比。成交按下一个开盘价，含 5bp 滑点和 1bp 手续费；期权按 Black-Scholes（VIX 当波动率）加 5 美分。\n\n"
           + "\n".join(lines) + "\n")
    open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
