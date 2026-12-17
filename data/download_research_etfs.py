"""Wider ETF universe for strategy research only (not used by the live books).

Breadth matters: strategies that survive out of sample tend to spread bets over many
weakly correlated markets. This adds international equity, real estate, commodities,
currencies and more bond segments. Runs in GitHub Actions (Yahoo is blocked in the
Claude sandbox) and writes data/research_etfs.csv.gz in the same long format as
data/etf_prices.csv.gz.

usage: python data/download_research_etfs.py
"""
import os

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "research_etfs.csv.gz")
TICKERS = ("VIXM VIXY EFA EEM EWJ VGK VWO EWZ FXI VNQ IYR DBC USO UNG SLV DBA GDX UUP FXE FXY FXA "
           "LQD TIP SHY AGG EMB MUB IBB KRE XRT XHB ITB XME OIH KBE").split()


def main():
    df = yf.download(TICKERS, start="2007-01-01", auto_adjust=True, group_by="ticker",
                     progress=False, threads=True)
    rows = []
    for t in TICKERS:
        if t not in df.columns.get_level_values(0):
            print("missing", t)
            continue
        x = df[t].dropna(subset=["Close"]).reset_index()
        x.columns = [c.lower() for c in x.columns]
        x["ticker"] = t
        rows.append(x[["date", "ticker", "open", "high", "low", "close", "volume"]])
    out = pd.concat(rows, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    out.to_csv(OUT, index=False)
    print(OUT, out["ticker"].nunique(), "tickers", out["date"].min(), out["date"].max())


if __name__ == "__main__":
    main()
