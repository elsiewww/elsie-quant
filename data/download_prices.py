"""Download daily adjusted OHLCV from Yahoo Finance (yfinance) into data/prices.csv.

usage: python data/download_prices.py [--start 2018-01-01]
"""
from __future__ import annotations

import argparse
import os
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))

ETFS = "SPY QQQ IWM DIA BIL TLT IEF GLD HYG XLK XLF XLE XLV XLY XLP XLI XLB XLU XLRE XLC SMH MTUM VLUE QUAL USMV SIZE IWF TQQQ UPRO SPXL QLD SSO SOXL TMF ^VIX".split()
STOCKS = pd.read_csv(os.path.join(HERE, "..", "config", "universe.csv"))["ticker"].tolist()


COVER = 0.95


def clean(out: pd.DataFrame, now=None) -> pd.DataFrame:
    """Drop bars that are not real closes yet.

    2026-12-16: a run GitHub delayed to 04:34 ET got a 12-15 bar from Yahoo with volume
    but no prices, and a pre-market 12-16 bar. Rows without a close are dropped, and so is
    today's bar (New York date) before 16:30 ET, when it can only be partial.
    """
    out = out.dropna(subset=["close"]).copy()
    out["date"] = pd.to_datetime(out["date"]).dt.tz_localize(None).dt.normalize()
    now = now or pd.Timestamp.now(tz="America/New_York")
    if now.hour * 60 + now.minute < 16 * 60 + 30:
        out = out[out["date"] < now.tz_localize(None).normalize()]
    # a day counts only when almost every ticker has its close; Yahoo filled 12-15 for the ETFs
    # hours before the stocks, and a half-filled day makes the books mark holdings at NaN
    n = out["ticker"].nunique()
    full = out.groupby("date")["ticker"].nunique() >= COVER * n
    if full.any():
        out = out[out["date"] <= full[full].index.max()]
    return out.sort_values(["ticker", "date"])


def patch_missing(raw: pd.DataFrame, fetch, limit: int = 600) -> tuple[pd.DataFrame, list]:
    """Refetch, one ticker at a time, the latest day the batch download left half-filled.

    Yahoo's batch call sometimes returns today's close for the ETFs but blanks for many
    stocks (12-16 evening). `fetch(ticker)` returns that ticker's recent bars in the same
    columns; rows it adds are only those the batch did not have.
    """
    raw = raw.dropna(subset=["close"])
    if raw.empty:
        return raw, []
    raw = raw.assign(date=pd.to_datetime(raw["date"]).dt.tz_localize(None).dt.normalize())
    last = raw["date"].max()
    have = set(raw.loc[raw["date"] == last, "ticker"])
    allt = raw["ticker"].unique()
    missing = [t for t in allt if t not in have]
    if not missing or len(missing) > limit:
        return raw, []
    got = []
    for t in missing:
        try:
            sub = fetch(t)
        except Exception as e:  # network hiccup: leave it to the next run
            print("single retry failed", t, e); continue
        if sub is None or sub.empty:
            continue
        sub = sub.dropna(subset=["close"]).assign(ticker=t)
        sub["date"] = pd.to_datetime(sub["date"]).dt.tz_localize(None).dt.normalize()
        got.append(sub[sub["date"] > raw.loc[raw["ticker"] == t, "date"].max()])
    if not got:
        return raw, []
    add = pd.concat(got)
    return pd.concat([raw, add[raw.columns]]), sorted(add["ticker"].unique())


def retry_failed(frames, failed, fetch):
    """Fetch each failed ticker alone; returns (frames, still_failed)."""
    still = []
    for t in failed:
        try:
            sub = fetch(t)
        except Exception as e:  # network hiccup: leave it to the next run
            print("single retry failed", t, e); sub = None
        if sub is None or sub.empty:
            still.append(t); continue
        sub = sub.dropna(subset=["close"]).assign(ticker=t)
        sub["date"] = pd.to_datetime(sub["date"]).dt.tz_localize(None).dt.normalize()
        frames.append(sub[["date", "ticker", "open", "high", "low", "close", "volume"]])
        print("recovered", t, "alone")
    return frames, still


def _single(yf, start=None):
    def fetch(t):
        kw = {"start": start} if start else {"period": "1mo"}
        h = yf.Ticker(t).history(auto_adjust=True, **kw)
        if h.empty:
            return h
        return h.rename(columns=str.lower).reset_index().rename(columns={"Date": "date"})[
            ["date", "open", "high", "low", "close", "volume"]]
    return fetch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2008-01-01")
    a = ap.parse_args()
    import yfinance as yf
    tickers = ETFS + STOCKS
    frames, failed = [], []
    for i in range(0, len(tickers), 50):
        batch = tickers[i:i + 50]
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
    # a ticker missing from its whole batch (12-18: TLT) gets one full-history retry on its own
    frames, failed = retry_failed(frames, failed, _single(yf, start=a.start))
    raw, patched = patch_missing(pd.concat(frames), _single(yf))
    if patched:
        print(f"refetched the latest day one by one for {len(patched)} tickers")
    out = clean(raw)
    out.to_csv(os.path.join(HERE, "prices.csv"), index=False)
    # compressed snapshot committed to the repo so research sessions can work offline
    out.to_csv(os.path.join(HERE, "prices.csv.gz"), index=False, float_format="%.6g", compression="gzip")
    g = out.groupby("ticker")["date"].agg(["count", "min", "max"])
    with open(os.path.join(HERE, "download_log.txt"), "w") as fh:
        fh.write(g.to_string() + f"\n\nfailed: {failed}\npatched one by one: {patched}\n")
    print(f"saved {out.ticker.nunique()} tickers, last date {out.date.max()}, failed={failed}")


if __name__ == "__main__":
    main()
