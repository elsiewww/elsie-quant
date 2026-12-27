"""Shared helpers: price table with split factors, Black-Scholes, cash rate."""
import glob
import os

import numpy as np
import pandas as pd
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ETFS = ["SPY"]          # DoltHub has no QQQ or IWM chains
STOCKS = ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL", "AMD"]


def load_prices():
    """Yahoo 'close' is split-adjusted. raw = close * f, where f = product of splits after that day."""
    p = pd.read_csv(f"{DATA}/prices.csv.gz", parse_dates=["date"]).sort_values(["ticker", "date"])
    out = {}
    for t, g in p.groupby("ticker"):
        g = g.set_index("date").copy()
        s = g.split.replace(0, 1.0)
        g["f"] = s[::-1].cumprod()[::-1] / s  # splits strictly after the day
        g["ma20"] = g.close.rolling(20).mean()
        out[t] = g
    return out


def cash_index(index):
    b = pd.read_csv(os.path.join(HERE, "..", "data", "BIL.csv"), parse_dates=["Date"]).set_index("Date").Close
    return b.reindex(b.index.union(index)).ffill().bfill().reindex(index)


def bs(S, K, T, sig, kind):
    """Black-Scholes, zero rate (all horizons here are at most six weeks)."""
    T = np.maximum(T, 1e-9)
    d1 = (np.log(S / K) + 0.5 * sig**2 * T) / (sig * np.sqrt(T))
    c = S * norm.cdf(d1) - K * norm.cdf(d1 - sig * np.sqrt(T))
    return c if kind == "C" else c - S + K


def implied_vol(price, S, K, T, kind):
    lo, hi = 0.01, 5.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if bs(S, K, T, mid, kind) < price else (lo, mid)
    return mid


def bs_delta_call(S, K, T, sig):
    T = max(T, 1e-9)
    return norm.cdf((np.log(S / K) + 0.5 * sig**2 * T) / (sig * np.sqrt(T)))


def load_dolthub():
    q = pd.concat([pd.read_csv(f, parse_dates=["date", "expiration"]) for f in sorted(glob.glob(f"{DATA}/dolthub_*.csv.gz"))])
    return q.drop_duplicates(["act_symbol", "date", "expiration", "strike", "call_put"])
