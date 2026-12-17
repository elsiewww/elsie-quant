"""Small account options sleeve: which delta and expiry? (BACKLOG #8)

Runs the live small book (quantlab/books.py, same code) over 2010-2026 for each
combination of short-put delta (0.15 / 0.20 / 0.30) and days to expiry (30 / 45, plus
the live 35). Chosen on train (2010-2022) by the options sleeve's P&L and the book's
Sharpe; validation (2023-2026) only reported. Usage: python backtest/books/opt_params.py [delta dte]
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

OUT = os.path.dirname(os.path.abspath(__file__))


def one(p, ind, delta, dte):
    B.OPT_DELTA, B.OPT_DTE = delta, dte
    b = B.BOOKS["small"]
    bk = {"key": "small", "name": b["name"], "desc": "", "start_cash": b["cash"], "cash": float(b["cash"]),
          "pos": {}, "opt": None, "opt_pnl": 0.0, "orders": [], "hist": [], "trades": [], "last": None,
          "live_from": "2100-01-01"}
    for d in p.close.index[p.close.index >= "2010-01-04"]:
        B.step(bk, p, ind, d)
    s = pd.Series({pd.Timestamp(h["date"]): h["equity"] for h in bk["hist"]})
    res = {}
    for w, a, z in [("train", "2010-01-01", "2022-12-31"), ("valid", "2023-01-01", "2026-12-31")]:
        x = s.loc[a:z]; r = x.pct_change().dropna()
        ot = [t for t in bk["trades"] if t["tag"] == "options" and t["pnl"] is not None and a <= t["date"] <= z]
        res[w] = {"cagr": (x.iloc[-1] / x.iloc[0]) ** (252 / len(r)) - 1, "sharpe": r.mean() / r.std() * np.sqrt(252),
                  "mdd": float((x / x.cummax() - 1).min()), "opt_n": len(ot), "opt_pnl": sum(t["pnl"] for t in ot),
                  "opt_win": np.mean([t["pnl"] > 0 for t in ot]) if ot else 0.0}
    return res


def main():
    p = load_panel(); ind = B.Ind(p)
    grid = [(float(sys.argv[1]), int(sys.argv[2]))] if len(sys.argv) > 2 else \
        [(dl, dt) for dl in (0.15, 0.20, 0.30) for dt in (30, 35, 45)]
    path = os.path.join(OUT, "opt_params.json")
    allr = json.load(open(path)) if os.path.exists(path) else {}
    for dl, dt in grid:
        allr[f"{dl:.2f}/{dt}"] = one(p, ind, dl, dt)
        print(dl, dt, allr[f"{dl:.2f}/{dt}"], flush=True)
        json.dump(allr, open(path, "w"), indent=1, default=float)


if __name__ == "__main__":
    main()
