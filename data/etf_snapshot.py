"""Small daily snapshot of the ETF rows (incl. TQQQ/UPRO/...) so sessions without Yahoo
access can work with the latest ETF prices without committing the 40 MB stock file daily.
usage: python data/etf_snapshot.py   -> data/etf_prices.csv.gz

Merges into the existing snapshot: a bar already there is only replaced by a new bar
that has a close (2026-12-16: an empty Yahoo bar overwrote the good 12-15 closes).
"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from download_prices import ETFS  # noqa: E402

OUT = os.path.join(HERE, "etf_prices.csv.gz")


def merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    new = new[new["ticker"].isin(ETFS)].dropna(subset=["close"])
    old = old.dropna(subset=["close"])
    for d in (old, new):
        d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    out = pd.concat([old, new], ignore_index=True).drop_duplicates(["date", "ticker"], keep="last")
    return out.sort_values(["ticker", "date"])


if __name__ == "__main__":
    new = pd.read_csv(os.path.join(HERE, "prices.csv"))
    old = pd.read_csv(OUT) if os.path.exists(OUT) else new.iloc[:0]
    out = merge(old, new)
    out.to_csv(OUT, index=False)
    print("etf_prices.csv.gz", out["ticker"].nunique(), "tickers, last", out["date"].max())
