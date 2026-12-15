"""Small daily snapshot of the ETF rows (incl. TQQQ/UPRO/...) so sessions without Yahoo
access can work with the latest ETF prices without committing the 40 MB stock file daily.
usage: python data/etf_snapshot.py   -> data/etf_prices.csv.gz
"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from download_prices import ETFS  # noqa: E402

df = pd.read_csv(os.path.join(HERE, "prices.csv"))
df[df["ticker"].isin(ETFS)].to_csv(os.path.join(HERE, "etf_prices.csv.gz"), index=False)
print("etf_prices.csv.gz", df[df["ticker"].isin(ETFS)]["ticker"].nunique(), "tickers")
