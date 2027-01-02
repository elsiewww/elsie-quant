"""How much the VIX and QQQ switches depend on when the trade fills: signal close vs next open, and 0-2 days late.
Real UPRO/TQQQ prices since March 2010, 6bp per switch. Writes fills.csv."""
import os
import numpy as np
import pandas as pd
from voltrade import market, HERE

m = market()
e = pd.read_csv(os.path.join(HERE, "..", "..", "data", "etf_prices.csv.gz"), parse_dates=["date"])
O, C = (e.pivot(index="date", columns="ticker", values=f).reindex(m.index) for f in ("open", "close"))
vix = (m["^VIX"].rolling(10).mean() > np.log(m.SPY).diff().rolling(10).std() * 252**.5 * 100).astype(float)
qqq = (m.QQQ > m.QQQ.rolling(200).mean()).astype(float)


def run(sig, t, late, fill):
    w = sig.shift(1 + late).fillna(0)
    cost = 6e-4 * w.diff().abs().fillna(0)
    if fill == "signal close":
        return w * C[t].pct_change() + (1 - w) * m.r_bil - cost
    old = w.shift(1).fillna(0)          # yesterday's position is held overnight, today's from the open
    return (1 + old * (O[t] / C[t].shift(1) - 1)) * (1 + w * (C[t] / O[t] - 1)) * (1 + (1 - w) * m.r_bil) - 1 - cost


def stat(r):
    r = r["2010-03-01":]
    q, x = (1 + r).cumprod(), r - m.r_bil.reindex(r.index)
    return dict(cagr=q.iloc[-1]**(252 / len(r)) - 1, sharpe=x.mean() / x.std() * 252**.5, maxdd=(q / q.cummax() - 1).min(),
                y2026=(1 + r["2026":]).prod() - 1)


rows = [dict(book="SPY", late=0, fill="", **stat(m.r_spy))]
for late in (0, 1, 2):
    for fill in ("signal close", "next open"):
        v, q = run(vix, "UPRO", late, fill), run(qqq, "TQQQ", late, fill)
        rows += [dict(book=b, late=late, fill=fill, **stat(r)) for b, r in (("vix", v), ("qqq", q), ("half", (v + q) / 2))]
out = pd.DataFrame(rows).round(3)
out.to_csv(os.path.join(HERE, "fills.csv"), index=False)
print(out.to_string(index=False))
