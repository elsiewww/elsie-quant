"""What is left after the option tests: volatility as a position switch, and capped doubling on SPY itself.

Signals use the prior close; 5 bp per side on turnover, financing at the T-bill rate, 0.95%/yr fund fee plus 1%/yr drag at 3x."""
import numpy as np
import pandas as pd

from common import HERE
from voltrade import RULES, market, stats

m = market()
c, r, bil = m.SPY, m.r_spy.values, m.r_bil.values
YEARS = [("2008-19", "2008", "2020"), ("2020-26", "2020", "2027"), ("all", "2008", "2027")]


def run(w):
    """w: SPY exposure decided at each close, earned the next day."""
    w = np.r_[0, np.asarray(w, float)[:-1]]
    x = w * r + (1 - w) * bil - np.where(w > 1, .0195 / 252 * (w - 1) / 2, 0)
    # daily-reset funds: only changes in target exposure cost money
    return x - 5e-4 * np.abs(np.diff(np.r_[0, w]))


rv10 = np.log(c).diff().rolling(10).std() * 252**.5 * 100
calm = m["^VIX"].rolling(10).mean() > rv10
up = c > m.ma200
S = {"SPY": np.ones(len(m)), "SPY 3x always": np.full(len(m), 3.), "3x when VIX10 > RV10": np.where(calm, 3, 0),
     "3x when VIX10 > RV10 and above 200d": np.where(calm & up, 3, 0), "3x above 200d": np.where(up, 3, 0)}
for days, lab in ((5, "week"), (21, "month")):          # doubling: 1x, 2x, 3x (cap) after 0, 1, 2+ losing periods in a row
    lev, k = np.ones(len(m)), 0
    for i in range(days, len(m)):
        if i % days == 0:
            k = k + 1 if c.iloc[i] < c.iloc[i - days] else 0
        lev[i] = min(2**k, 3)
    S[f"SPY doubled after a losing {lab} (cap 3x)"] = lev
    S[f"SPY doubled after a losing {lab}, only above 200d"] = np.where(up, lev, 0)
    S[f"constant {lev.mean():.2f}x (same average as doubling by {lab})"] = np.full(len(m), lev.mean())
rows = []
X = {k: run(w) for k, w in S.items()}
X["QQQ trend 3x"] = m.r_agg.values
X["half QQQ trend 3x, half VIX switch"] = .5 * m.r_agg.values + .5 * X["3x when VIX10 > RV10"]
for k, x in X.items():
    d = dict(strategy=k)
    for lab, a, b in YEARS:
        on = (m.index >= a) & (m.index < b) & (np.arange(len(m)) > 200)
        s = stats(x[on], bil[on])
        d.update({f"cagr {lab}": s["cagr"], f"sharpe {lab}": s["sharpe"], f"dd {lab}": s["dd"]})
    rows.append(d)
o = pd.DataFrame(rows)
o.round(4).to_csv(f"{HERE}/combo.csv", index=False)
print(o.round(3).to_string())
print(m.index[-1].date(), "VIX10", round(m["^VIX"].rolling(10).mean().iloc[-1], 1), "RV10", round(rv10.iloc[-1], 1), "SPY", round(c.iloc[-1], 1), "200d", round(m.ma200.iloc[-1], 1))


def dbl(days, off, cap=3, lag=0):
    lev, k = np.ones(len(m)), 0
    for i in range(days + off, len(m)):
        if (i - off) % days == 0:
            k = k + 1 if c.iloc[i] < c.iloc[i - days] else 0
        lev[i] = min(2**k, cap)
    return np.r_[np.ones(lag), lev[:len(lev) - lag]] if lag else lev


# does capped doubling beat a constant position of the same average size, for other period lengths, start days and one day late?
rows = []
for days in (1, 2, 3, 5, 7, 10, 15, 21, 42):
    for off in sorted({0, days // 3, days // 2, days - 1}):
        for lag in (0, 1):
            w = dbl(days, off, lag=lag)
            x, y = run(w), run(np.full(len(m), w.mean()))
            d = dict(days=days, start=off, late=lag, avg=w.mean())
            for lab, a, b in YEARS:
                on = (m.index >= a) & (m.index < b) & (np.arange(len(m)) > 200)
                s, t = stats(x[on], bil[on]), stats(y[on], bil[on])
                d.update({f"extra {lab}": s["cagr"] - t["cagr"], f"sharpe+ {lab}": s["sharpe"] - t["sharpe"], f"dd {lab}": s["dd"]})
            rows.append(d)
R = pd.DataFrame(rows)
R.round(4).to_csv(f"{HERE}/combo_robust.csv", index=False)
print(R.groupby(["days", "late"]).mean().round(3).to_string())

# VIX switch one day late, and block-bootstrap odds of a better Sharpe than SPY
rng = np.random.default_rng(0)


def odds(x, n=2000, block=63):
    e, s, T = x[201:] - bil[201:], r[201:] - bil[201:], len(x) - 201
    win = 0
    for _ in range(n):
        i = (rng.integers(0, T, T // block + 1)[:, None] + np.arange(block)).ravel()[:T] % T
        win += e[i].mean() / e[i].std() > s[i].mean() / s[i].std()
    return win / n


late = np.r_[0, np.where(calm, 3, 0)[:-1]]
for k, x in (("switch", X["3x when VIX10 > RV10"]), ("switch, one day late", run(late)), ("half and half", X["half QQQ trend 3x, half VIX switch"]),
             ("weekly doubling", X["SPY doubled after a losing week (cap 3x)"])):
    print(k, "P(Sharpe > SPY)", odds(x), {a: round(float(b), 3) for a, b in stats(x[201:], bil[201:]).items()}, "worst day", round(x.min(), 3))
y = pd.DataFrame({k: (1 + pd.Series(X[k], index=m.index)).groupby(m.index.year).prod() - 1 for k in ("SPY", "3x when VIX10 > RV10", "QQQ trend 3x", "half QQQ trend 3x, half VIX switch", "SPY doubled after a losing week (cap 3x)")})
print(y.round(2).to_string())
