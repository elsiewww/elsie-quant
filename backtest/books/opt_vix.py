"""Small account options: sell spreads only when VIX is high? (BACKLOG, 12-17)

Same live small book (quantlab/books.py), live delta/expiry, only changing the VIX
floor for opening a spread: 0 (live), 18, 20, 22, and 99 (no options at all).
Chosen on train 2010-2022 by the book's Sharpe; validation 2023-2026 must not be worse.
usage: python backtest/books/opt_vix.py <floor>
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from opt_params import one  # noqa: E402
from quantlab import books as B  # noqa: E402
from quantlab.data import load_panel  # noqa: E402

if __name__ == "__main__":
    v = float(sys.argv[1])
    B.OPT_VIX_MIN = v
    p = load_panel(); ind = B.Ind(p)
    res = one(p, ind, B.OPT_DELTA, B.OPT_DTE)
    print(json.dumps({"vix_min": v, **res}, default=float), flush=True)
