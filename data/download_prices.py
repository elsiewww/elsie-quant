"""Download daily adjusted OHLCV from Yahoo Finance (yfinance) into data/prices.csv.

usage: python data/download_prices.py [--start 2018-01-01]
"""
from __future__ import annotations

import argparse
import os
import time

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))

ETFS = "SPY QQQ IWM DIA BIL TLT IEF GLD HYG XLK XLF XLE XLV XLY XLP XLI XLB XLU XLRE XLC SMH MTUM VLUE QUAL USMV SIZE IWF ^VIX".split()
STOCKS = """AAPL ABBV ABT ACN ADBE AIG AMD AMGN AMT AMZN AVGO AXP BA BAC BK BKNG BLK BMY BRK-B C CAT CHTR CL
CMCSA COF COP COST CRM CSCO CVS CVX DE DHR DIS DUK EMR F FDX GD GE GILD GM GOOG GOOGL GS HD HON IBM INTC INTU
ISRG JNJ JPM KHC KO LIN LLY LMT LOW MA MCD MDLZ MDT MET META MMM MO MRK MS MSFT NEE NFLX NKE NVDA ORCL PEP PFE
PG PM PYPL QCOM RTX SBUX SCHW SO SPG T TGT TMO TMUS TSLA TXN UNH UNP UPS USB V VZ WFC WMT XOM PLTR""".split()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2018-01-01")
    a = ap.parse_args()
    tickers = ETFS + STOCKS
    frames, failed = [], []
    for i in range(0, len(tickers), 25):
        batch = tickers[i:i + 25]
        for attempt in range(3):
            try:
                df = yf.download(batch, start=a.start, auto_adjust=True, group_by="ticker",
                                 progress=False, threads=True)
                break
            except Exception as e:  # network hiccup
                print("retry", batch[0], e); time.sleep(5 * (attempt + 1))
        else:
            failed += batch; continue
        for t in batch:
            if t not in df.columns.get_level_values(0):
                failed.append(t); continue
            sub = df[t].dropna(how="all")
            if sub.empty:
                failed.append(t); continue
            sub = sub.rename(columns=str.lower).reset_index().rename(columns={"Date": "date"})
            sub["ticker"] = t
            frames.append(sub[["date", "ticker", "open", "high", "low", "close", "volume"]])
    out = pd.concat(frames).sort_values(["ticker", "date"])
    out.to_csv(os.path.join(HERE, "prices.csv"), index=False)
    # compressed snapshot committed to the repo so research sessions can work offline
    out.to_csv(os.path.join(HERE, "prices.csv.gz"), index=False, float_format="%.6g", compression="gzip")
    g = out.groupby("ticker")["date"].agg(["count", "min", "max"])
    with open(os.path.join(HERE, "download_log.txt"), "w") as fh:
        fh.write(g.to_string() + f"\n\nfailed: {failed}\n")
    print(f"saved {out.ticker.nunique()} tickers, last date {out.date.max()}, failed={failed}")


if __name__ == "__main__":
    main()
