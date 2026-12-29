"""One-off sector table from Yahoo: price action, risk and valuation for a list of tickers.

usage: python -m quantlab.sector_look cyber
writes reports/sectors/<name>.csv (summary), <name>_prices.csv (closes) and <name>_info.json
"""
import json
import sys

import pandas as pd

SETS = {"cyber": "CRWD PANW ZS FTNT NET OKTA S CHKP RBRK QLYS TENB VRNS GEN CIBR HACK BUG SPY QQQ IGV".split()}
INFO = ("currentPrice marketCap enterpriseValue forwardPE trailingPE enterpriseToRevenue totalRevenue "
        "revenueGrowth freeCashflow shortPercentOfFloat targetMeanPrice targetMedianPrice "
        "numberOfAnalystOpinions beta fiftyTwoWeekHigh forwardEps").split()


def summary(px: pd.DataFrame, vol: pd.DataFrame) -> pd.DataFrame:
    rows = {}
    for t in px:
        c = px[t].dropna()
        r = c.pct_change()
        last = c.iloc[-1]
        d = c.diff()
        up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
        dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
        prior = c[c.index < f"{c.index[-1].year}-01-01"]
        rows[t] = {
            "date": c.index[-1].date(), "close": last,
            "r1d": r.iloc[-1], "r5d": last / c.iloc[-6] - 1, "r21d": last / c.iloc[-22] - 1,
            "r63d": last / c.iloc[-64] - 1, "ytd": last / prior.iloc[-1] - 1 if len(prior) else None,
            "from_52w_high": last / c.iloc[-252:].max() - 1,
            "vs_ma20": last / c.iloc[-20:].mean() - 1, "vs_ma50": last / c.iloc[-50:].mean() - 1,
            "vs_ma200": last / c.iloc[-200:].mean() - 1, "rsi14": 100 * up / (up + dn),
            "vol21_ann": r.iloc[-21:].std() * 252 ** .5,
            "maxdd_1y": (c.iloc[-252:] / c.iloc[-252:].cummax() - 1).min(),
            "vol_ratio_5_63": vol[t].iloc[-5:].mean() / vol[t].iloc[-63:].mean()}
    return pd.DataFrame(rows).T


def main():
    import yfinance as yf
    name = sys.argv[1]
    df = yf.download(SETS[name], period="3y", auto_adjust=True, progress=False)
    px, vol = df["Close"], df["Volume"]
    info = {}
    for t in SETS[name]:
        k = yf.Ticker(t)
        try:
            i = k.info
            info[t] = {f: i.get(f) for f in INFO}
            info[t]["calendar"] = str(k.calendar)
            info[t]["next_year_eps"] = k.earnings_estimate["avg"].to_dict()
            info[t]["revenue_estimate"] = k.revenue_estimate[["avg", "growth"]].to_dict()
        except Exception as e:  # ETFs have no estimates; keep whatever was read
            info.setdefault(t, {})["error"] = str(e)
    out = "reports/sectors/" + name
    summary(px, vol).to_csv(out + ".csv", float_format="%.4f")
    px.to_csv(out + "_prices.csv", float_format="%.4f")
    json.dump(info, open(out + "_info.json", "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
