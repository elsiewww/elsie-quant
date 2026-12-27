"""Collect real option quotes and prices for the option backtests. Runs on GitHub Actions.

- DoltHub post-no-preference/options: end-of-day bid/ask, |delta| 0.3-0.7, expiries about 2-8 weeks out.
- Hugging Face CodyJiang/nvda-option-chains: NVDA end-of-day chains 2020-2022, expiries 0-4 days out.
- Hugging Face marilux-data/spy-options-eod-chains-sample: SPY chains, November 2026, expiries 0-4 days out.
- Cboe VIX1D / VIX9D history; Yahoo unadjusted prices, dividends and splits.
"""
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

TICKERS = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL", "AMD"]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DOLT = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master?q="
HF = "https://huggingface.co/datasets/"


def get(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "quant-research"}), timeout=timeout) as r:
        return r.read()


def dolt_day(day, symbols=TICKERS):
    syms = ",".join(f"'{s}'" for s in symbols + (["FB"] if "META" in symbols and day < "2022-07-01" else []))
    sql = ("select act_symbol,date,expiration,strike,call_put,bid,ask,vol,delta from option_chain "
           f"where date='{day}' and act_symbol in ({syms}) and abs(delta) between 0.3 and 0.7")
    for i in range(5):
        try:
            d = json.loads(get(DOLT + urllib.parse.quote(sql)))
            if d["query_execution_status"] in ("Success", "RowLimit"):
                rows = d["rows"]
                if len(rows) >= 1000 and len(symbols) > 1:  # response cap: split and retry
                    h = len(symbols) // 2
                    return dolt_day(day, symbols[:h]) + dolt_day(day, symbols[h:])
                return rows
            err = d["query_execution_message"]
        except Exception as e:
            err = str(e)
        time.sleep(3 * (i + 1))
    print("FAILED", day, err, flush=True)
    return [{"date": day, "act_symbol": "FAILED"}]


def dolthub(year, budget=1200):
    """Friday chains of one year, added to the days already saved. Stops after `budget` seconds and reports the days left out."""
    path = os.path.join(OUT, f"dolthub_{year}.csv.gz")
    old = pd.read_csv(path) if os.path.exists(path) else pd.DataFrame(columns=["date"])
    have = set(old.date)
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(f"{year}-01-01", min(f"{year}-12-31", "2026-12-24")) if d.dayofweek == 4]
    days = [d for d in days if d not in have]
    t0, rows, late = time.time(), [], []

    def one(day):
        if time.time() - t0 > budget:
            late.append(day)
            return []
        t = time.time()
        r = dolt_day(day)
        print(day, len(r), round(time.time() - t, 1), flush=True)
        return r

    with ThreadPoolExecutor(2) as ex:
        for part in ex.map(one, days):
            rows += part
    df = pd.DataFrame(rows)
    failed = df[df.act_symbol == "FAILED"].date.tolist() + late
    df = df[df.act_symbol != "FAILED"].replace({"act_symbol": {"FB": "META"}})
    df = pd.concat([old, df]) if len(old) else df
    return df.sort_values(["act_symbol", "date", "expiration", "strike"]), failed


def nvda():
    raw = pd.read_csv(io.BytesIO(get(HF + "CodyJiang/nvda-option-chains/resolve/main/nvda_2020_2022.csv", 600)),
                      skipinitialspace=True, encoding="utf-8-sig", low_memory=False)
    raw.columns = [c.strip(" []") for c in raw.columns]
    keep = ["QUOTE_DATE", "UNDERLYING_LAST", "EXPIRE_DATE", "DTE", "STRIKE", "C_BID", "C_ASK", "P_BID", "P_ASK", "C_IV", "P_IV"]
    raw = raw[keep]
    for c in keep:
        if c not in ("QUOTE_DATE", "EXPIRE_DATE"):
            raw[c] = pd.to_numeric(raw[c], errors="coerce")
    return raw[(raw.DTE <= 4.5) & ((raw.STRIKE / raw.UNDERLYING_LAST - 1).abs() < 0.08)].drop_duplicates()


def spy_nov():
    d = pd.read_csv(io.BytesIO(get(HF + "marilux-data/spy-options-eod-chains-sample/resolve/main/SPY_options_eod_2026-11.csv", 300)))
    dte = (pd.to_datetime(d.expiration) - pd.to_datetime(d.date)).dt.days
    return d[(dte <= 4) & ((d.strike / d.underlying_close - 1).abs() < 0.04)]


def prices():
    out = []
    for t in TICKERS:
        h = yf.Ticker(t).history(start="2010-01-01", auto_adjust=False).reset_index()
        h["ticker"] = t
        h["Date"] = h["Date"].dt.strftime("%Y-%m-%d")
        out.append(h[["ticker", "Date", "Open", "High", "Low", "Close", "Adj Close", "Dividends", "Stock Splits"]])
    df = pd.concat(out)
    df.columns = ["ticker", "date", "open", "high", "low", "close", "adj", "div", "split"]
    return df.round(4)


def main(part):
    """part: 'base' (small files, about a minute) or a year such as '2023' (DoltHub chains)."""
    os.makedirs(OUT, exist_ok=True)
    info = {}
    save = lambda df, n: (df.to_csv(f"{OUT}/{n}.csv.gz", index=False), info.update({n: len(df)}), print(n, len(df), flush=True))
    if part == "base":
        save(prices(), "prices")
        for x in ("VIX1D", "VIX9D"):
            save(pd.read_csv(io.BytesIO(get(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{x}_History.csv"))), x.lower())
        save(nvda(), "nvda_short")
        save(spy_nov(), "spy_nov2026")
    else:
        df, info["failed_days"] = dolthub(int(part))
        save(df, f"dolthub_{part}")
    json.dump(info, open(f"{OUT}/info_{part}.json", "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
