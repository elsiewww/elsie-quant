"""Rolling vs fixed factor selection (BACKLOG #10).

For every spec the generator has tested, compute its 21-day rank-IC series once (2010 on).
Fixed: pick specs with |IC t| >= 3 on 2010-2022 (sign from that window), score their IC in each later year.
Rolling: each year Y, pick on the previous W years only, score in Y.
Usage: python -m backtest.rolling.remine (needs data/prices.csv)"""
import json
import numpy as np
import pandas as pd
from quantlab import gen
from quantlab.data import load_panel, load_settings, membership
from quantlab.metrics import forward_returns, rank_ic_series, rebalance_dates

MIN_T = 3.0


def tstat(x):
    x = x.dropna()
    return x.mean() / x.std() * np.sqrt(len(x)) if len(x) > 10 and x.std() > 0 else 0.0


def pick(ics, a, b):
    out = {}
    for k, s in ics.items():
        w = s.loc[a:b]
        t = tstat(w)
        if abs(t) >= MIN_T and abs(w.mean()) >= 0.015:
            out[k] = np.sign(t)
    return out


def score(ics, chosen, y):
    if not chosen:
        return np.nan, 0
    v = [ics[k].loc[str(y)].mean() * d for k, d in chosen.items()]
    return float(np.nanmean(v)), len(chosen)


def main():
    s = load_settings()
    p = load_panel(); st = p.stocks; m = membership(p)
    fwd = forward_returns(p.close[st], 21)
    idx = p.close.index
    dates = rebalance_dates(idx[(idx >= "2010-01-01") & (idx <= idx[-22])], 21)
    names = sorted(set(pd.read_csv("state/mining/registry.csv")["name"]))
    ics = {}
    for i, n in enumerate(names):
        try:
            f = gen.build(n)(p)[st].replace([np.inf, -np.inf], np.nan).where(m)
            ics[n] = rank_ic_series(f, fwd, dates)
        except Exception as e:
            print("skip", n, e)
        if i % 50 == 0:
            print(i, len(names), flush=True)
    pd.DataFrame(ics).to_csv("backtest/rolling/spec_ic.csv.gz")
    rows = []
    fixed = pick(ics, "2010", "2022")
    for y in range(2016, 2027):
        r = {"year": y}
        if y >= 2023:
            r["fixed_2010_22"], r["n_fixed"] = score(ics, fixed, y)
        for W in (5, 8):
            r[f"roll{W}"], r[f"n_roll{W}"] = score(ics, pick(ics, str(y - W), str(y - 1)), y)
        r["expanding"], r["n_exp"] = score(ics, pick(ics, "2010", str(y - 1)), y)
        rows.append(r); print(r, flush=True)
    json.dump(rows, open("backtest/rolling/remine.json", "w"), indent=1)


if __name__ == "__main__":
    main()
