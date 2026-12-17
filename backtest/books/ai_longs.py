"""Trading plan: add more AI names to the pullback long rule? (BACKLOG #6)

Runs the live trader book (quantlab/books.py, same code) over 2010-2026 with a different
AI list. TSM is not in the price panel (S&P 500 members only), so NVDA, AMD and MSFT are
tested. Chosen on train (2010-2022) Sharpe; validation (2023-2026) must not get worse.
usage: python backtest/books/ai_longs.py AVGO,META,ORCL,NVDA
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from quantlab import books as B  # noqa: E402
from quantlab.data import load_panel  # noqa: E402


def main(names):
    B.AI[:] = names
    p = load_panel(); ind = B.Ind(p)
    b = B.BOOKS["trader"]
    bk = {"key": "trader", "name": b["name"], "desc": "", "start_cash": b["cash"], "cash": float(b["cash"]),
          "pos": {}, "opt": None, "opt_pnl": 0.0, "orders": [], "hist": [], "trades": [], "last": None,
          "live_from": "2100-01-01"}
    for d in p.close.index[p.close.index >= "2010-01-04"]:
        B.step(bk, p, ind, d)
    s = pd.Series({pd.Timestamp(h["date"]): h["equity"] for h in bk["hist"]})
    res = {}
    for w, a, z in [("train", "2010-01-01", "2022-12-31"), ("valid", "2023-01-01", "2026-12-31")]:
        x = s.loc[a:z]; r = x.pct_change().dropna()
        lt = [t for t in bk["trades"] if t["tag"] == "ai_long" and t["pnl"] is not None and a <= t["date"] <= z]
        by = {}
        for t in lt:
            by[t["ticker"]] = by.get(t["ticker"], 0) + t["pnl"]
        res[w] = {"cagr": (x.iloc[-1] / x.iloc[0]) ** (252 / len(r)) - 1, "sharpe": r.mean() / r.std() * np.sqrt(252),
                  "mdd": float((x / x.cummax() - 1).min()), "long_n": len(lt), "long_pnl": sum(t["pnl"] for t in lt),
                  "by": {k: round(v) for k, v in by.items()}}
    print(json.dumps({",".join(names): res}, default=float))


if __name__ == "__main__":
    main(sys.argv[1].split(","))
