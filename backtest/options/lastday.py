"""Buy an at-the-money option at the close, one trading day before it expires, hold to settlement;
after a losing trade double the premium spent, after a winning trade go back to the base bet.

Three data sets:
  nvda_real   NVDA 2020-2022, real bid/ask on the day before expiry (weekly)
  spy_model   SPY since daily expiries began, priced from Cboe VIX1D, scaled to real SPY quotes (daily)
  spy_long    SPY 2011-2022, priced from VIX9D, scaled the same way (weekly)
  stocks_model  8 large stocks 2019-2026, weekly, priced from the DoltHub two-week implied volatility,
                scaled to the real NVDA quotes; trades over an earnings release are left out
"""
import os

import numpy as np
import pandas as pd

from common import DATA, HERE, STOCKS, load_dolthub, load_prices

FEE = 0.0065
ACCOUNT, BASE, CAP = 5000.0, 100.0, 4       # base bet 2% of the account; the capped version stops after 4 doublings
SIDES = ["call", "put", "trend"]


def next_day_payoffs(g, days):
    """Entry-day close, next-day close in the same share units, and the 20-day trend."""
    i = g.index.get_indexer(days)
    keep = (i >= 0) & (i + 1 < len(g))
    i = i[keep]
    f = g.f.values
    S0 = g.close.values[i] * f[i]
    S1 = g.close.values[i + 1] * f[i]
    return pd.DataFrame(dict(date=g.index[i], exp=g.index[i + 1], S0=S0, S1=S1, up=(g.close > g.ma20).values[i])), keep


def add_sides(d, cost_c, cost_p, K):
    """Return on premium for each side; cost already includes the ask and commission."""
    d["R_call"] = np.maximum(d.S1 - K, 0) / cost_c - 1
    d["R_put"] = np.maximum(K - d.S1, 0) / cost_p - 1
    d["R_trend"] = np.where(d.up, d.R_call, d.R_put)
    d["cost_c"], d["cost_p"] = cost_c, cost_p
    return d


def atm_model(S, K, sd, half):
    """Bachelier price with one-day standard deviation sd (in $), plus half the bid/ask spread and commission."""
    from scipy.stats import norm
    x = (S - K) / sd
    c = sd * (x * norm.cdf(x) + norm.pdf(x))
    return c + half + FEE, c - (S - K) + half + FEE


def nvda_real(px):
    q = pd.read_csv(f"{DATA}/nvda_short.csv.gz", parse_dates=["QUOTE_DATE", "EXPIRE_DATE"])
    g = px["NVDA"]
    nxt = pd.Series(g.index[1:], index=g.index[:-1])
    q = q[(q.QUOTE_DATE.map(nxt) == q.EXPIRE_DATE) & (q.C_BID > 0) & (q.P_BID > 0)]
    q["gap"] = (q.STRIKE - q.UNDERLYING_LAST).abs()
    q = q.sort_values("gap").groupby("QUOTE_DATE").head(1).sort_values("QUOTE_DATE")
    d, keep = next_day_payoffs(g, pd.DatetimeIndex(q.QUOTE_DATE))
    q = q[keep].reset_index(drop=True)
    ok = (d.S0 / q.UNDERLYING_LAST - 1).abs() < 0.02          # vendor spot must match Yahoo
    print("nvda rows", len(q), "matching spot", ok.sum())
    d, q = d[ok].reset_index(drop=True), q[ok].reset_index(drop=True)
    d["straddle_mid"] = (q.C_BID + q.C_ASK + q.P_BID + q.P_ASK) / 2 / d.S0
    d["half"] = ((q.C_ASK - q.C_BID) + (q.P_ASK - q.P_BID)) / 4 / d.S0
    return add_sides(d, q.C_ASK + FEE, q.P_ASK + FEE, q.STRIKE)


def spy_calibration(px, vix1d, vix9d):
    q = pd.read_csv(f"{DATA}/spy_nov2026.csv.gz", parse_dates=["date", "expiration"])
    g = px["SPY"]
    nxt = pd.Series(g.index[1:], index=g.index[:-1])
    q = q[q.date.map(nxt) == q.expiration]
    w = q.pivot_table(index=["date", "strike"], columns="type", values=["bid", "ask", "underlying_close"], aggfunc="first").dropna()
    w.columns = [f"{a}_{b}" for a, b in w.columns]
    w = w.reset_index()
    w["gap"] = (w.strike - w.underlying_close_C).abs()
    w = w.sort_values("gap").groupby("date").head(1).set_index("date").sort_index()
    mid = (w.bid_C + w.ask_C + w.bid_P + w.ask_P) / 2
    half = ((w.ask_C - w.bid_C) + (w.ask_P - w.bid_P)) / 4
    sd = mid / 0.7979 / w.underlying_close_C
    r1 = sd / (vix1d.reindex(w.index) / 100 / 252**0.5)
    r9 = sd / (vix9d.reindex(w.index) / 100 / 252**0.5)
    print("SPY calibration days", len(w), "real/VIX1D median", round(r1.median(), 3), "iqr", r1.quantile([.25, .75]).round(3).tolist(),
          "real/VIX9D", round(r9.median(), 3), "half spread $", round(half.median(), 3))
    return r1.median(), half.median()


def spy_model(g, vol, k, half, days):
    d, keep = next_day_payoffs(g, days)
    d["vol"] = vol.reindex(d.date).values
    d = d.dropna().reset_index(drop=True)
    K = d.S0.round()
    sd = d.S0 * d.vol / 100 / 252**0.5 * k
    d["straddle_mid"] = 0.7979 * sd / d.S0
    return add_sides(d, *atm_model(d.S0, K, sd, half), K)


def stocks_model(px, k, half_frac):
    q = load_dolthub()
    q["near"] = (q.delta.abs() - 0.5).abs()
    iv = (q[(q.near < 0.12) & (q.vol > 0)].sort_values(["act_symbol", "date", "expiration", "near"])
          .groupby(["act_symbol", "date", "expiration"]).vol.apply(lambda x: x.iloc[:2].mean()).reset_index()
          .groupby(["act_symbol", "date"]).first().vol)
    e = pd.read_csv(os.path.join(HERE, "..", "..", "data", "earnings_dates.csv.gz"), parse_dates=["accepted"])
    out = {}
    for t in STOCKS:
        g = px[t]
        fri = g.index[:-1][(g.index[1:].dayofweek == 4)]
        d, _ = next_day_payoffs(g, fri)
        s = iv.loc[t]
        s = s[~s.index.duplicated()]
        d = pd.merge_asof(d, s.rename("vol").reset_index(), on="date", tolerance=pd.Timedelta(days=3)).dropna()
        er = e[e.ticker == t].accepted
        hit = [((er >= a + pd.Timedelta(hours=15)) & (er <= b + pd.Timedelta(hours=16))).any() for a, b in zip(d.date, d.exp)]
        d = d[~np.array(hit) & (d.date <= er.max() + pd.Timedelta(days=80))].reset_index(drop=True)
        sd = d.S0 * d.vol / 252**0.5 * k
        d["straddle_mid"] = 0.7979 * sd / d.S0
        out[t] = add_sides(d, *atm_model(d.S0, d.S0, sd, d.S0 * half_frac), d.S0)
    return out, iv


def simulate(R, mode, start=0, n=None):
    """Returns final equity, lowest equity, largest bet, busted?, trades done."""
    eq, bet, lost, low, big = ACCOUNT, BASE, 0, ACCOUNT, 0.0
    seq = R[start:] if n is None else R[start:start + n]
    for i, r in enumerate(seq):
        if bet > eq:
            return eq, low, big, True, i
        eq += bet * r
        big, low = max(big, bet), min(low, eq)
        lost = 0 if r > 0 else lost + 1
        if mode == "cap" and lost > CAP:
            lost = 0
        bet = BASE if mode == "flat" or lost == 0 else bet * 2
    return eq, low, big, False, len(seq)


def contracts_double(d, side, account, start, n):
    """Whole contracts: 1, 2, 4, 8 ... until a win. Returns final equity and whether the next bet was unaffordable."""
    eq, q = account, 1
    call = d.up if side == "trend" else pd.Series(side == "call", index=d.index)
    cost = np.where(call, d.cost_c, d.cost_p)[start:start + n] * 100
    for c, r in zip(cost, d[f"R_{side}"].values[start:start + n]):
        if q * c > eq:
            return eq, True
        eq += q * c * r
        q = 1 if r > 0 else q * 2
    return eq, False


def streak(R):
    best = cur = 0
    for r in R:
        cur = cur + 1 if r <= 0 else 0
        best = max(best, cur)
    return best


def summarise(name, d, per_year, group=None):
    rows = []
    for s in SIDES:
        parts = [x[f"R_{s}"].values for x in group] if group else [d[f"R_{s}"].values]
        allR = np.concatenate(parts)
        row = dict(data=name, side=s, trades=len(allR), win=(allR > 0).mean(), avg_ret=allR.mean(),
                   t=allR.mean() / allR.std() * len(allR)**0.5, max_loss_streak=max(map(streak, parts)))
        for mode in ("flat", "double", "cap"):
            sims = [simulate(p, mode, i, per_year) for p in parts for i in range(0, max(1, len(p) - per_year + 1))]
            a = np.array([x[0] for x in sims])
            row |= {f"{mode}_bust": np.mean([x[3] for x in sims]), f"{mode}_median": np.median(a) / ACCOUNT - 1,
                    f"{mode}_mean": a.mean() / ACCOUNT - 1, f"{mode}_p_profit": (a > ACCOUNT).mean()}
            if len(parts) == 1:
                eq, low, big, bust, n = simulate(parts[0], mode)
                row |= {f"{mode}_full_end": eq, f"{mode}_full_bust_trade": n if bust else None, f"{mode}_full_maxbet": big}
            else:
                full = [simulate(p, mode) for p in parts]
                row |= {f"{mode}_full_bust_share": np.mean([x[3] for x in full])}
        rows.append(row)
    return rows


def main():
    px = load_prices()
    rd = lambda n: pd.read_csv(f"{DATA}/{n}.csv.gz", parse_dates=["DATE"]).set_index("DATE").CLOSE
    v1, v9 = rd("vix1d"), rd("vix9d")
    spy = px["SPY"]
    k1, half = spy_calibration(px, v1, v9)
    both = pd.concat([v1, v9], axis=1, keys=["a", "b"]).dropna()
    k9 = k1 * (both.a / both.b).median()
    print("k9", round(k9, 3))
    nv = nvda_real(px)
    daily = spy.index[spy.index >= "2022-11-14"]
    m = spy_model(spy, v1, k1, half, daily)
    thu = spy.index[:-1][spy.index[1:].dayofweek == 4]
    lng = spy_model(spy, v9, k9, half, thu[thu < "2022-11-14"])
    # scale the two-week IV to NVDA's real one-day price
    st, iv = stocks_model(px, 1.0, 0.0)
    nviv = pd.merge_asof(nv[["date", "straddle_mid", "half"]], iv.loc["NVDA"].rename("vol").reset_index(), on="date",
                         tolerance=pd.Timedelta(days=3)).dropna()
    ks = (nviv.straddle_mid / 0.7979 / (nviv.vol / 252**0.5))
    print("NVDA one-day / two-week IV: median", round(ks.median(), 3), "iqr", ks.quantile([.25, .75]).round(3).tolist(), "n", len(ks),
          "half spread % of spot", round(nviv.half.median() * 100, 4))
    st, _ = stocks_model(px, ks.median(), nviv.half.median())
    rows = summarise("nvda_real", nv, 52) + summarise("spy_model", m, 252) + summarise("spy_long", lng, 52)
    rows += summarise("stocks_model", None, 52, list(st.values()))
    res = pd.DataFrame(rows)
    res.round(4).to_csv(f"{HERE}/lastday_results.csv", index=False)
    pd.concat([nv.assign(data="nvda_real", ticker="NVDA"), m.assign(data="spy_model", ticker="SPY"), lng.assign(data="spy_long", ticker="SPY")]
              + [x.assign(data="stocks_model", ticker=t) for t, x in st.items()]).round(5).to_csv(f"{HERE}/lastday_trades.csv.gz", index=False)
    pd.set_option("display.width", 250)
    print(res.set_index(["data", "side"]).round(3).T.to_string())
    for n, x in [("nvda", nv), ("spy", m), ("long", lng)] + list(st.items()):
        print(n, len(x), x.date.min().date(), x.date.max().date(), "implied move", round(x.straddle_mid.mean() * 100, 3), "actual",
              round(((x.S1 / x.S0 - 1).abs()).mean() * 100, 3))
    # how much does the price assumption matter? cheaper or dearer options, SPY daily
    sens = []
    for m_ in (0.8, 0.9, 1.0, 1.1):
        for r in summarise(f"x{m_}", spy_model(spy, v1, k1 * m_, half, daily), 252):
            sens.append({k: r[k] for k in ("data", "side", "win", "avg_ret", "flat_median", "double_bust", "double_median", "double_mean")})
    pd.DataFrame(sens).round(4).to_csv(f"{HERE}/lastday_sensitivity.csv", index=False)
    print(pd.DataFrame(sens).round(3).to_string())
    con = []
    for name, d, n in (("SPY daily", m, 252), ("NVDA weekly", nv, 52)):
        for acct in (5000, 25000, 100000):
            for side in SIDES:
                o = [contracts_double(d, side, acct, i, n) for i in range(len(d) - n + 1)]
                f = np.array([x[0] for x in o]) / acct - 1
                con.append(dict(data=name, account=acct, side=side, one_contract=(d.cost_c.mean() + d.cost_p.mean()) * 50,
                                bust=np.mean([x[1] for x in o]), median=np.median(f), mean=f.mean(), p_profit=(f > 0).mean()))
    pd.DataFrame(con).round(4).to_csv(f"{HERE}/lastday_contracts.csv", index=False)
    print(pd.DataFrame(con).round(3).to_string())
    # fair game: keep the win rate, scale payoffs so every bet has exactly zero expected return
    rng = np.random.default_rng(0)
    R = m.R_call.values
    fair = np.where(R > 0, (R + 1), 0)
    fair = fair / fair.mean() - 1
    sims = [simulate(rng.choice(fair, 252), "double") for _ in range(5000)]
    a = np.array([x[0] for x in sims])
    print("fair game double: bust", np.mean([x[3] for x in sims]), "median", np.median(a) / ACCOUNT - 1, "mean", a.mean() / ACCOUNT - 1, "win", (fair > 0).mean())


if __name__ == "__main__":
    main()
