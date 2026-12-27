"""Straddle + stock, about 30 days to expiry, held to expiry, then rolled. Entry at real DoltHub bid/ask.

A  buy 100 shares + buy the at-the-money straddle
B  buy 100 shares + sell the at-the-money straddle, strike value held in cash (covered straddle)
C  buy the straddle and trade shares daily to stay delta-neutral (gamma scalping)
Benchmarks: the stock itself; half stock and half T-bills (same capital use as B).
Daily marks between entry and expiry use Black-Scholes at the entry implied volatility.
"""
import json

import numpy as np
import pandas as pd

from common import DATA, ETFS, HERE, STOCKS, bs, bs_delta_call, cash_index, implied_vol, load_prices

FEE = 0.0065      # $ per share per option leg ($0.65 a contract)
SLIP = 0.0001     # stock slippage per $ traded
STRATS = ["stock", "half", "A", "B", "C"]


def pick(q, entry_lo=25, entry_hi=38):
    """One near-the-money call/put pair per (date, expiry)."""
    w = q.pivot_table(index=["date", "expiration", "strike"], columns="call_put", values=["bid", "ask"], aggfunc="first").dropna()
    w.columns = [f"{a}_{b[0].lower()}" for a, b in w.columns]
    w = w.reset_index()
    w["dte"] = (w.expiration - w.date).dt.days
    w = w[w.dte.between(entry_lo, entry_hi) & (w.bid_c > 0) & (w.bid_p > 0) & (w.ask_c >= w.bid_c) & (w.ask_p >= w.bid_p)]
    # strike where call and put mids are closest is the at-the-forward strike
    w["gap"] = ((w.ask_c + w.bid_c) - (w.ask_p + w.bid_p)).abs() / 2
    w = w.sort_values(["date", "dte", "gap"])
    w["pref"] = (w.dte - 30).abs()
    return w.sort_values(["date", "pref", "gap"]).groupby("date").head(1).set_index("date")


def run_ticker(t, px, quotes, start_offset=0):
    g = px[t]
    w = pick(quotes[quotes.act_symbol == t])
    w = w[w.index.isin(g.index)]
    trades, daily = [], {s: [] for s in STRATS}
    dates = w.index[start_offset:]
    free_from = pd.Timestamp("1900-01-01")
    cash = cash_index(g.index)
    for d in dates:
        if d < free_from:
            continue
        r = w.loc[d]
        path = g.loc[d:r.expiration]
        if path.index[-1] < r.expiration - pd.Timedelta(days=4) or r.expiration > g.index[-1]:
            break
        f = path.f.iloc[0]
        S = path.close.values * f                    # in entry-day share units
        div = (path["div"].values * f)
        div[0] = 0
        cdiv = div.cumsum()
        S0, K = S[0], r.strike
        if abs(K / S0 - 1) > 0.06:                    # bad quote or split mismatch
            continue
        pay, rec = r.ask_c + r.ask_p + 2 * FEE, r.bid_c + r.bid_p - 2 * FEE
        mid = (r.ask_c + r.ask_p + r.bid_c + r.bid_p) / 2
        days = (path.index - d).days.values
        T = np.maximum((r.expiration - path.index).days.values, 0) / 365
        T[-1] = 0
        ivc = implied_vol((r.ask_c + r.bid_c) / 2, S0, K, T[0], "C")
        ivp = implied_vol((r.ask_p + r.bid_p) / 2, S0, K, T[0], "P")
        val = bs(S, K, T, ivc, "C") + bs(S, K, T, ivp, "P")
        val[-1] = abs(S[-1] - K)
        rf = cash.loc[path.index].values / cash.loc[d]
        # delta hedge: shares held over (i, i+1] offset the straddle's delta at i
        iv = (ivc + ivp) / 2
        h = np.array([-(2 * bs_delta_call(S[i], K, T[i], iv) - 1) for i in range(len(S) - 1)])
        dS = np.diff(S) + np.diff(cdiv)
        cost = SLIP * np.abs(np.diff(np.r_[0, h, 0])) * S
        hedge = np.r_[0, np.cumsum(h * dS)] - np.cumsum(cost)
        eq = {
            "stock": (S + cdiv) / S0,
            "half": 0.5 * (S + cdiv) / S0 + 0.5 * rf,
            "A": (S + cdiv + val) / (S0 + pay),
            "B": (S + cdiv - val + (K + rec) * rf) / (S0 + K),
            "C": rf + (val - pay + hedge) / S0,
        }
        for k in STRATS:
            e = eq[k].copy()
            e[0] = 1.0
            daily[k].append(pd.Series(e[1:] / np.r_[1.0, e[1:-1]] - 1, index=path.index[1:]))
        trades.append(dict(ticker=t, date=d, exp=r.expiration, S0=S0, K=K, ST=S[-1], dte=r.dte, iv=iv, mid=mid / S0,
                           spread=(pay - rec) / mid, move=abs(S[-1] - K) / S0,
                           long_pnl=(val[-1] - pay) / S0, short_pnl=(rec - val[-1]) / S0,
                           long_on_prem=val[-1] / pay - 1, **{f"r_{k}": eq[k][-1] - 1 for k in STRATS}))
        free_from = r.expiration
    return pd.DataFrame(trades), pd.DataFrame({k: pd.concat(v) for k, v in daily.items()})


def stats(r):
    e = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    return dict(cagr=e.iloc[-1] ** (1 / yrs) - 1, vol=r.std() * 252**0.5, dd=(e / e.cummax().clip(lower=1) - 1).min(),
                total=e.iloc[-1] - 1)


def main():
    px = load_prices()
    q = pd.read_csv(f"{DATA}/dolthub.csv.gz", parse_dates=["date", "expiration"])
    tr, daily = {}, {}
    for t in ETFS + STOCKS:
        tr[t], daily[t] = run_ticker(t, px, q)
    trades = pd.concat(tr.values())
    trades.round(5).to_csv(f"{HERE}/straddle_trades.csv", index=False)
    cash_r = cash_index(px["SPY"].index).pct_change()
    rows = []

    def add(name, d, n):
        for k in STRATS:
            s = stats(d[k])
            ex = d[k] - cash_r.reindex(d.index)
            s["sharpe"] = ex.mean() / ex.std() * 252**0.5
            rows.append(dict(name=name, strat=k, trades=n, first=str(d.index[0].date()), last=str(d.index[-1].date()), **s))

    for t in daily:
        add(t, daily[t], len(tr[t]))
    for name, group in (("ETF3", ETFS), ("STOCK8", STOCKS), ("ALL11", ETFS + STOCKS)):
        d = pd.DataFrame({k: pd.concat([daily[t][k] for t in group], axis=1).mean(axis=1) for k in STRATS})
        add(name, d, sum(len(tr[t]) for t in group))
        d.to_csv(f"{HERE}/straddle_daily_{name}.csv.gz")
    res = pd.DataFrame(rows)
    res.round(4).to_csv(f"{HERE}/straddle_results.csv", index=False)
    print(res.pivot(index="name", columns="strat", values=["cagr", "dd", "sharpe"]).round(2).to_string())
    e = trades.assign(grp=np.where(trades.ticker.isin(ETFS), "ETF", "STOCK"))
    agg = lambda x: pd.Series(dict(n=len(x), mid=x.mid.mean(), move=x.move.mean(), spread=x.spread.median(),
                                   long_win=(x.long_pnl > 0).mean(), long_pnl=x.long_pnl.mean(), short_pnl=x.short_pnl.mean(),
                                   on_prem=x.long_on_prem.mean(), t_long=x.long_pnl.mean() / x.long_pnl.std() * len(x)**0.5,
                                   worst_short=x.short_pnl.min()))
    edge = pd.concat([e.groupby("grp").apply(agg, include_groups=False), e.groupby("ticker").apply(agg, include_groups=False)])
    edge.round(4).to_csv(f"{HERE}/straddle_edge.csv")
    print(edge.round(4).to_string())
    print(e.assign(y=e.date.dt.year).groupby("y")[["mid", "move", "long_pnl", "short_pnl", "r_stock", "r_A", "r_B", "r_C"]].mean().round(4).to_string())
    # start-date sensitivity: shift the first entry by up to four weeks
    sens = []
    for off in (4, 8, 12, 16):
        dd = {t: run_ticker(t, px, q, off)[1] for t in ETFS + STOCKS}
        d = pd.DataFrame({k: pd.concat([dd[t][k] for t in dd], axis=1).mean(axis=1) for k in STRATS})
        sens.append({k: stats(d[k])["cagr"] for k in STRATS})
    print(pd.DataFrame(sens).round(4))
    pd.DataFrame(sens).round(4).to_csv(f"{HERE}/straddle_start_sensitivity.csv", index=False)


if __name__ == "__main__":
    main()
