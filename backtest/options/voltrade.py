"""Trading SPY's volatility, with and without doubling, alone and next to a stock core.

Monthly trades, 2008-2026: every Friday close opens a 4-week position (four overlapping tranches), held to expiry.
Next-day trades, 2022-2026: opened at the close, settled at the next close.
Prices are modelled: implied vol = VIX (or VIX1D) x a multiple by moneyness. The multiples are medians of real SPY
quotes (DoltHub 2020-26 for monthly, November 2026 for next-day). The real-quote check is in straddle_edge.csv.

  long    buy the at-the-money straddle
  hedged  buy the straddle and trade SPY daily to stay delta-neutral
  fly     sell the straddle, buy a put and a call one expected move away (loss is capped)
  condor  sell a strangle half a move away, buy wings 1.25 moves away
Rules are chosen on 2008-2019 only; 2020-2026 is the test period.
"""
import os

import numpy as np
import pandas as pd
from scipy.stats import norm

from common import DATA, HERE, bs, load_prices

FEE = 0.65 / 100                       # $ a share a leg
SPLIT = "2020-01-01"
MZ, MK = [-2.5, -2, -1, -.5, 0, .5, 1], [1.55, 1.42, 1.10, .96, .85, .74, .74]      # monthly smile, x VIX
DZ = [-4, -3, -2, -1.5, -1, -.5, 0, .5, 1, 1.5, 2, 2.5, 3, 4]                       # next-day smile, x VIX1D
DK = [1.62, 1.40, 1.21, 1.13, 1.063, 1.005, .948, .883, .836, .822, .894, 1.0, 1.15, 1.52]
LEGS = {"long": [(1, 0, "C"), (1, 0, "P")], "fly": [(-1, 0, "C"), (-1, 0, "P"), (1, 1, "C"), (1, -1, "P")],
        "condor": [(-1, .5, "C"), (-1, -.5, "P"), (1, 1.25, "C"), (1, -1.25, "P")]}


def market():
    e = pd.read_csv(os.path.join(HERE, "..", "..", "data", "etf_prices.csv.gz"), parse_dates=["date"])
    m = e.pivot(index="date", columns="ticker", values="close")[["SPY", "QQQ", "BIL", "^VIX"]].dropna()
    r = m.pct_change().fillna(0)
    spy = load_prices()["SPY"]
    # option payoffs need the price without dividends; 2008-09 uses an average 2% yield
    dy = (spy["div"] / spy.close.shift()).reindex(m.index)
    pr = r.SPY - dy.where(m.index >= spy.index[1], 0.02 / 252).fillna(0)
    m["px"] = (1 + pr).cumprod() * 100
    m["scale"] = spy.close.reindex(m.index).bfill() / m.px              # $ level, for per-share costs
    m["rv"] = np.log(m.px).diff().rolling(20).std() * 252**.5 * 100
    m["ma200"], m["vma"] = m.SPY.rolling(200).mean(), m["^VIX"].rolling(20).mean()
    m["r_spy"], m["r_bil"] = r.SPY, r.BIL
    on = (m.QQQ > m.QQQ.rolling(200).mean()).shift(1).shift(1).fillna(False).astype(bool)   # signal at close, trade next close
    lev = 3 * r.QQQ - 2 * r.BIL - 0.0285 / 252
    m["r_agg"] = np.where(on, lev, r.BIL) - 0.0005 * (on.astype(int).diff().abs().fillna(0))
    return m


def monthly(m, vrp=1.0):
    """One row per Friday entry; paths[name] holds the running profit as a share of spot. vrp scales every option price."""
    P, V, dt = m.px.values, m["^VIX"].values, m.index
    wk = dt.isocalendar().week.values.astype(int)
    ends = np.where(wk != np.r_[wk[1:], -1])[0]
    rows, paths = [], {k: [] for k in ["long", "hedged", "fly", "condor"]}
    for a in range(len(ends) - 4):
        i, j = ends[a], ends[a + 4]
        if i < 200:
            continue
        S0, S = P[i], P[i:j + 1]
        T = (dt[j] - dt[i:j + 1]).days.values / 365
        sd0 = V[i] / 100 * T[0]**.5
        fee, hs = FEE / m.scale.values[i], .035 / m.scale.values[i]
        rec = dict(date=dt[i], exp=dt[j], i=i, j=j, tranche=a % 4, vix=V[i], rv=m.rv.values[i], up=m.SPY.values[i] > m.ma200.values[i],
                   vma=m.vma.values[i], move=abs(S[-1] / S0 - 1))
        for name, legs in LEGS.items():
            val, cost, risk = np.zeros(len(S)), 0., 0.
            for n, z, t in legs:
                K = S0 * np.exp(z * sd0)
                zt = np.log(K / S) / np.maximum(V[i:j + 1] / 100 * T**.5, 1e-6)
                iv = V[i:j + 1] / 100 * np.interp(zt, MZ, MK) * vrp
                p = bs(S, K, T, iv, t)
                p[-1] = max(S[-1] - K, 0) if t == "C" else max(K - S[-1], 0)
                val += n * p
                cost += (hs if z == 0 or abs(z) == .5 else hs * .6) + fee
            pnl = (val - val[0] - cost) / S0
            pnl[0] = 0
            if name == "long":
                risk = (val[0] + cost) / S0
                iv = V[i:j + 1] / 100 * .85 * vrp
                d = 2 * norm.cdf((np.log(S[:-1] / S0) + .5 * iv[:-1]**2 * T[:-1]) / (iv[:-1] * T[:-1]**.5)) - 1
                h = np.r_[0, np.cumsum(-d * np.diff(S))] - np.cumsum(1e-4 * np.abs(np.diff(np.r_[0, -d, 0])) * S)
                paths["hedged"].append(pnl + h / S0)
                rec["R_hedged"], rec["risk_hedged"] = (pnl + h / S0)[-1], risk
            else:
                width = S0 * (np.exp(legs[2][1] * sd0) - np.exp(legs[0][1] * sd0))
                risk = (width + val[0] + cost) / S0                     # val[0] is minus the credit
            paths[name].append(pnl)
            rec[f"R_{name}"], rec[f"risk_{name}"] = pnl[-1], risk
        rows.append(rec)
    return pd.DataFrame(rows), paths


RULES = {
    "always": lambda t: np.ones(len(t), bool),
    "IV>RV": lambda t: t.vix * .85 > t.rv,
    "IV<RV": lambda t: t.vix * .85 <= t.rv,
    "SPY>200d": lambda t: t.up,
    "SPY<200d": lambda t: ~t.up,
    "VIX<20d avg": lambda t: t.vix < t.vma,
    "VIX>20d avg": lambda t: t.vix >= t.vma,
    "VIX<15": lambda t: t.vix < 15,
    "VIX>25": lambda t: t.vix > 25,
    "IV>RV & SPY>200d": lambda t: (t.vix * .85 > t.rv) & t.up,
}


def tstat(x, lag=4):
    """Newey-West t of the mean; overlapping 4-week trades."""
    x = np.asarray(x, float) - 0
    n, e = len(x), x - x.mean()
    s = e @ e / n + 2 * sum((1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n for k in range(1, lag + 1))
    return x.mean() / (s / n)**.5


def rule_table(t):
    out = []
    for name in ["long", "hedged", "fly", "condor"]:
        for rn, f in RULES.items():
            for per, mask in (("2008-19", t.date < SPLIT), ("2020-26", t.date >= SPLIT)):
                x = t[f(t) & mask]
                if len(x) < 20:
                    continue
                r = x[f"R_{name}"] / x[f"risk_{name}"]
                out.append(dict(trade=name, rule=rn, period=per, n=len(x), win=(r > 0).mean(), avg_on_risk=r.mean(), t=tstat(r), worst=r.min()))
    o = pd.DataFrame(out)
    return o.pivot(index=["trade", "rule"], columns="period", values=["n", "win", "avg_on_risk", "t"])


def sleeve(t, paths, name, on, risk, n):
    """Daily P&L as a share of equity. Each week 1/4 of the risk budget goes on: profit per day = risk/4 x pnl/risk_i."""
    out = np.zeros(n)
    for k, (i, j, r, o) in enumerate(zip(t.i, t.j, t[f"risk_{name}"], on)):
        if o:
            out[i + 1:j + 1] += risk / 4 / r * np.diff(paths[name][k])
    return out


def stats(r, cash):
    e = np.cumprod(1 + r)
    y = len(r) / 252
    return dict(cagr=e[-1]**(1 / y) - 1, dd=(e / np.maximum.accumulate(np.r_[1, e])[1:] - 1).min(), sharpe=(r - cash).mean() / (r - cash).std() * 252**.5)


def doubling(x, mode, base=.02, acct=5000., per=12):
    """x: profit per $ at risk, one after another. Every start, `per` trades. Stops when the next bet exceeds the account."""
    fin, bust = [], 0
    for s in range(0, len(x) - per + 1):
        eq, bet = acct, base * acct
        for r in x[s:s + per]:
            if bet > eq:
                bust += 1
                break
            eq += bet * r
            if mode == "double after loss":
                bet = bet * 2 if r < 0 else base * acct
            elif mode == "double after win":
                bet = min(bet * 2, 4 * base * acct) if r > 0 else base * acct
        fin.append(eq / acct - 1)
    f = np.array(fin)
    return dict(starts=len(f), bust=bust / len(f), median=np.median(f), mean=f.mean(), p5=np.quantile(f, .05), profit=(f > 0).mean())


def next_day(m, scale=1.0):
    v = pd.read_csv(f"{DATA}/vix1d.csv.gz")
    v = v.assign(date=pd.to_datetime(v.DATE)).set_index("date").CLOSE.reindex(m.index)
    d = pd.DataFrame(dict(S0=m.px, S1=m.px.shift(-1), v=v, scale=m.scale, vix=m["^VIX"], up=m.SPY > m.ma200, rv=m.rv)).loc["2022-11-14":].dropna()
    sd = d.S0 * d.v / 100 / 252**.5
    for name, legs in LEGS.items():
        val, pay, cost = 0, 0, 0
        for n, z, t in legs:
            K = d.S0 + z * sd
            s = sd * np.interp(z, DZ, DK) * scale
            x = (d.S0 - K) / s
            c = s * (x * norm.cdf(x) + norm.pdf(x))
            val = val + n * (c if t == "C" else c - d.S0 + K)
            pay = pay + n * (np.maximum(d.S1 - K, 0) if t == "C" else np.maximum(K - d.S1, 0))
            cost = cost + ((.02 if z == 0 else .0125) + FEE) / d.scale
        risk = val + cost if name == "long" else (legs[2][1] - legs[0][1]) * sd + val + cost
        d[f"r_{name}"] = (pay - val - cost) / risk
    return d


def main():
    m = market()
    t, paths = monthly(m)
    real = pd.read_csv(f"{HERE}/straddle_trades.csv", parse_dates=["date"]).query("ticker=='SPY'")
    j = real.merge(t, on="date")
    print("model vs real straddle price, share of spot:", len(j), j.risk_long.mean().round(4), (j.mid * (28 / j.dte)**.5).mean().round(4))
    tab = rule_table(t)
    tab.round(3).to_csv(f"{HERE}/vol_rules.csv")
    print(tab.round(3).to_string())

    nd = next_day(m)
    print("\nnext-day trades", len(nd))
    rows = []
    for sc in (.9, 1, 1.1):
        z = next_day(m, sc)
        for k in LEGS:
            r = z[f"r_{k}"]
            h = z.index < "2024-12-01"
            rows.append(dict(price_scale=sc, trade=k, n=len(r), win=(r > 0).mean(), avg=r.mean(), t=tstat(r, 1), first_half=r[h].mean(), second_half=r[~h].mean()))
    pd.DataFrame(rows).round(3).to_csv(f"{HERE}/vol_nextday.csv", index=False)
    print(pd.DataFrame(rows).round(3).to_string())

    rows = []
    for k in ["long", "hedged", "fly", "condor"]:
        r = [(t[f"R_{k}"] / t[f"risk_{k}"])[t.tranche == q].values for q in range(4)]
        for mode in ["fixed", "double after loss", "double after win"]:
            s = pd.DataFrame([doubling(x, mode) for x in r]).mean()
            rows.append(dict(data="monthly 2008-26, 12 trades", trade=k, sizing=mode, **s))
    for k in LEGS:
        for mode in ["fixed", "double after loss", "double after win"]:
            rows.append(dict(data="next-day 2022-26, 250 trades", trade=k, sizing=mode, **doubling(nd[f"r_{k}"].values, mode, per=250)))
    dbl = pd.DataFrame(rows)
    dbl.round(3).to_csv(f"{HERE}/vol_doubling.csv", index=False)
    print(dbl.round(3).to_string())

    n = len(m)
    cash = m.r_bil.values
    rows = []
    rules = [("none", "always", 0)] + [(k, rn, sg) for k in ["long", "hedged", "fly", "condor"] for rn, sg in (("always", 0), ("IV>RV", 0), ("IV<RV", 0), ("SPY>200d", 0), ("SPY<200d", 0), ("IV>RV & SPY>200d", 0))]
    s0 = t.i.iloc[0] + 1
    mid = m.index.searchsorted(pd.Timestamp(SPLIT))
    for core, cr in (("cash", cash), ("SPY", m.r_spy.values), ("QQQ trend 3x", m.r_agg.values)):
        for k, rn, _ in rules:
            for risk in ((0,) if k == "none" else (.05, .10)):
                p = 0 if k == "none" else sleeve(t, paths, k, RULES[rn](t), risk, n)
                r = cr + p
                a, b, c = (stats(r[u:v], cash[u:v]) for u, v in ((s0, mid), (mid, n), (s0, n)))
                rows.append(dict(core=core, sleeve=k, rule=rn, risk=risk, cagr_08_19=a["cagr"], sh_08_19=a["sharpe"], dd_08_19=a["dd"],
                                 cagr_20_26=b["cagr"], sh_20_26=b["sharpe"], dd_20_26=b["dd"], cagr=c["cagr"], sharpe=c["sharpe"], dd=c["dd"]))
    co = pd.DataFrame(rows)
    co.round(3).to_csv(f"{HERE}/vol_combos.csv", index=False)
    print(co.round(3).to_string())


if __name__ == "__main__":
    main()
