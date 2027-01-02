"""Sell the SPY straddle and trade SPY daily to stay delta-neutral: works in the VIX model, not on real quotes.

real_quotes()  every DoltHub date 2020-2026, sold at the bid
model()        2008-2026 from VIX, optional wings, sized by notional, next to a stock core, and with doubling
shuffle()      is a doubling result luck? reshuffle the same trades
"""
import numpy as np
import pandas as pd

from common import HERE, bs, implied_vol, load_dolthub, load_prices
from straddle import FEE, SLIP, pick
from voltrade import MK, MZ, RULES, SPLIT, doubling, market, monthly, next_day, stats, tstat


def real_quotes(m, hedge_iv=None):
    g = load_prices()["SPY"]
    q = load_dolthub()
    w = pick(q[q.act_symbol == "SPY"])
    rows = []
    for d, r in w[w.index.isin(g.index)].iterrows():
        path = g.loc[d:r.expiration]
        if r.expiration > g.index[-1]:
            break
        S, K = path.close.values, r.strike
        if abs(K / S[0] - 1) > .03:
            continue
        T = np.maximum((r.expiration - path.index).days.values, 0) / 365
        iv0 = (implied_vol((r.ask_c + r.bid_c) / 2, S[0], K, T[0], "C") + implied_vol((r.ask_p + r.bid_p) / 2, S[0], K, T[0], "P")) / 2
        vix = m["^VIX"].reindex(path.index).ffill().values
        iv = iv0 * vix / vix[0]                          # delta uses today's VIX, scaled to the entry quote
        dl = 2 * (bs(S[:-1] * 1.0005, K, T[:-1], iv[:-1], "C") - bs(S[:-1] * .9995, K, T[:-1], iv[:-1], "C")) / (S[:-1] * .001) - 1
        dS = np.diff(S) + path["div"].values[1:]
        hedge = (dl * dS).sum() - SLIP * (np.abs(np.diff(np.r_[0, dl, 0])) * S).sum()
        rec = r.bid_c + r.bid_p - 2 * FEE
        naked = rec - abs(S[-1] - K)
        rows.append(dict(date=d, exp=r.expiration, prem=rec, S0=S[0], up=m.SPY[d] > m.ma200[d], vix=vix[0], rv=m.rv[d],
                         naked=naked / rec, hedged=(naked + hedge) / rec, h_spot=(naked + hedge) / S[0]))
    return pd.DataFrame(rows)


def model(m, wing=None, vrp=1.0):
    """Daily profit paths per $ of spot for a short straddle (optionally with wings), hedged daily."""
    t, _ = monthly(m)
    P, V, dt = m.px.values, m["^VIX"].values, m.index
    paths = []
    for i, j in zip(t.i, t.j):
        S, S0 = P[i:j + 1], P[i]
        T = (dt[j] - dt[i:j + 1]).days.values / 365
        sd0 = V[i] / 100 * T[0]**.5
        legs = [(-1, 0, "C"), (-1, 0, "P")] + ([(1, wing, "C"), (1, -wing, "P")] if wing else [])
        val, dl = np.zeros(len(S)), np.zeros(len(S))
        for n, z, k in legs:
            K = S0 * np.exp(z * sd0)
            iv = V[i:j + 1] / 100 * np.interp(np.log(K / S) / np.maximum(V[i:j + 1] / 100 * T**.5, 1e-6), MZ, MK) * vrp
            p = bs(S, K, T, iv, k)
            p[-1] = max(S[-1] - K, 0) if k == "C" else max(K - S[-1], 0)
            val += n * p
            dl += n * (bs(S * 1.0005, K, T, iv, k) - bs(S * .9995, K, T, iv, k)) / (S * .001)
        h = -dl[:-1]
        pnl = val - val[0] + np.r_[0, np.cumsum(h * np.diff(S))] - np.cumsum(1e-4 * np.abs(np.diff(np.r_[0, h, 0])) * S)
        pnl[1:] -= len(legs) * (.035 + FEE) / m.scale.values[i]
        paths.append(pnl / S0)
    prem = t.risk_long.values
    return t, paths, np.array([p[-1] for p in paths]) / prem


def book(t, paths, on, notional, n):
    out = np.zeros(n)
    for i, j, p, o in zip(t.i, t.j, paths, on):
        if o:
            out[i + 1:j + 1] += notional / 4 * np.diff(p)
    return out


def main():
    m = market()
    r = real_quotes(m)
    r.to_csv(f"{HERE}/shortvol_real.csv", index=False, float_format="%.5f")
    rows = []
    for rn in ("always", "SPY>200d", "SPY<200d", "IV>RV", "IV>RV & SPY>200d"):
        x = r[RULES[rn](r)]
        for lab, y in (("all", x), ("2020-22", x[x.date < "2023"]), ("2023-26", x[x.date >= "2023"])):
            rows.append(dict(rule=rn, period=lab, n=len(y), win=(y.hedged > 0).mean(), hedged=y.hedged.mean(), t=tstat(y.hedged, 12), worst=y.hedged.min(),
                             per_spot=y.h_spot.mean(), naked=y.naked.mean(), t_naked=tstat(y.naked, 12), worst_naked=y.naked.min()))
    rr = pd.DataFrame(rows)
    rr.round(4).to_csv(f"{HERE}/shortvol_real_summary.csv", index=False)
    print("REAL QUOTES, profit per $ of premium\n", rr.round(3).to_string())

    n, cash = len(m), m.r_bil.values
    mid = m.index.searchsorted(pd.Timestamp(SPLIT))
    rows = []
    for wing in (None, 1.5, 2.5):
        for vrp in (1.0, .95, .9):
            t, paths, R = model(m, wing, vrp)
            for rn in ("always", "SPY>200d"):
                on = RULES[rn](t).values if rn != "always" else np.ones(len(t), bool)
                a, b = (t.date < SPLIT) & on, (t.date >= SPLIT) & on
                for core, cr in (("cash", cash), ("SPY", m.r_spy.values), ("QQQ trend 3x", m.r_agg.values)):
                    for w in (0, 1, 2, 3):
                        if (w == 0 and (wing or vrp != 1 or rn != "always")) or (vrp != 1 and core != "cash"):
                            continue
                        x = cr + book(t, paths, on, w, n)
                        s = [stats(x[u:v], cash[u:v]) for u, v in ((t.i[0] + 1, mid), (mid, n), (t.i[0] + 1, n))]
                        rows.append(dict(wing=wing or 0, price=vrp, rule=rn, core=core, notional=w, avg_08_19=R[a].mean(), t_08_19=tstat(R[a]), avg_20_26=R[b].mean(), t_20_26=tstat(R[b]),
                                         cagr1=s[0]["cagr"], sh1=s[0]["sharpe"], dd1=s[0]["dd"], cagr2=s[1]["cagr"], sh2=s[1]["sharpe"], dd2=s[1]["dd"], cagr=s[2]["cagr"], sharpe=s[2]["sharpe"], dd=s[2]["dd"], worst_day=x.min()))
    o = pd.DataFrame(rows)
    o.round(4).to_csv(f"{HERE}/shortvol_model.csv", index=False)
    print(o.round(3).to_string())

    rng = np.random.default_rng(0)
    nd = next_day(m)
    rows = []
    t, _, R = model(m)
    for lab, x, per in (("next-day condor", nd.r_condor.values, 250), ("next-day iron fly", nd.r_fly.values, 250), ("next-day long straddle", nd.r_long.values, 250),
                        ("monthly hedged short straddle", R[(t.tranche == 0).values], 60)):
        for mode in ("fixed", "double after loss"):
            act = doubling(x, mode, per=per)
            sh = pd.DataFrame([doubling(rng.choice(x, per), mode, per=per) for _ in range(4000)])
            rows.append(dict(trade=lab, sizing=mode, trades=per, actual_bust=act["bust"], actual_median=act["median"], actual_profit=act["profit"],
                             shuffled_bust=sh.bust.mean(), shuffled_median=sh["median"].median(), shuffled_mean=sh["mean"].mean(), shuffled_p5=sh["median"].quantile(.05), shuffled_profit=sh.profit.mean()))
    s = pd.DataFrame(rows)
    s.round(3).to_csv(f"{HERE}/shortvol_shuffle.csv", index=False)
    print(s.round(3).to_string())


if __name__ == "__main__":
    main()
