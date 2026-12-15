"""Download point-in-time fundamentals from SEC EDGAR (free) for the stock universe.

Runs on GitHub Actions (the dev sandbox can't reach sec.gov). Output:
  data/fundamentals.csv.gz  long table: ticker, item, end, start, filed, form, val
  data/splits.csv.gz        ticker, date, ratio (Yahoo), to put share counts in today's units

Point in time: every fact keeps the date it was FIRST filed. Later filings that
repeat an old number (comparatives) are dropped, so a factor can only use a
number on or after the day the SEC received it.

Mapping uses SEC's current ticker -> CIK file, so stocks that changed ticker or
were delisted may be missing (the price universe has the same survivorship issue).
SEC asks for a descriptive User-Agent and <= 10 requests a second.
"""
from __future__ import annotations

import gzip
import io
import json
import os
import sys
import time
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = os.environ.get("SEC_USER_AGENT", "quant-research-bot research-bot@users.noreply.github.com")

# item -> list of (taxonomy, concept, unit); first concept with data wins per period
ITEMS = {
    "ni": [("us-gaap", "NetIncomeLoss", "USD"), ("us-gaap", "ProfitLoss", "USD")],
    "rev": [("us-gaap", "Revenues", "USD"),
            ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "USD"),
            ("us-gaap", "SalesRevenueNet", "USD")],
    "cogs": [("us-gaap", "CostOfRevenue", "USD"), ("us-gaap", "CostOfGoodsAndServicesSold", "USD"),
             ("us-gaap", "CostOfGoodsSold", "USD")],
    "gp": [("us-gaap", "GrossProfit", "USD")],
    "cfo": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities", "USD"),
            ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", "USD")],
    "assets": [("us-gaap", "Assets", "USD")],
    "equity": [("us-gaap", "StockholdersEquity", "USD"),
               ("us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "USD")],
    "shares": [("dei", "EntityCommonStockSharesOutstanding", "shares"),
               ("us-gaap", "CommonStockSharesOutstanding", "shares")],
}
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F"}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw
        except Exception as e:  # noqa: BLE001
            print(f"  {url}: {type(e).__name__} {getattr(e, 'code', '')} {e}", file=sys.stderr, flush=True)
            if getattr(e, "code", None) == 404:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed {url}")


def facts_rows(ticker: str, data: dict) -> list[dict]:
    out = []
    for item, concepts in ITEMS.items():
        for tax, concept, unit in concepts:
            units = data.get("facts", {}).get(tax, {}).get(concept, {}).get("units", {})
            for f in units.get(unit, []):
                if f.get("form") not in FORMS or f.get("val") is None or not f.get("filed"):
                    continue
                out.append({"ticker": ticker, "item": item, "concept": concept,
                            "end": f["end"], "start": f.get("start", ""), "filed": f["filed"],
                            "form": f["form"], "val": f["val"]})
    return out


def main():
    u = pd.read_csv(os.path.join(ROOT, "config", "universe.csv"))
    tick = json.loads(get("https://www.sec.gov/files/company_tickers.json"))
    cik = {v["ticker"].upper().replace("-", "."): int(v["cik_str"]) for v in tick.values()}
    rows, missing = [], []
    for i, t in enumerate(u["ticker"]):
        c = cik.get(t.upper().replace("-", "."))
        if c is None:
            missing.append(t); continue
        try:
            data = json.loads(get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json"))
        except Exception as e:  # noqa: BLE001
            missing.append(t); print(f"{t}: {e}", file=sys.stderr); continue
        rows += facts_rows(t, data)
        time.sleep(0.12)
        if i % 50 == 0:
            print(f"{i}/{len(u)} rows={len(rows)}", flush=True)
    df = pd.DataFrame(rows)
    # concept priority, then first filing of each (item, period) = point in time
    pri = {(it, c): k for it, cs in ITEMS.items() for k, (_, c, _) in enumerate(cs)}
    df["pri"] = [pri[(a, b)] for a, b in zip(df["item"], df["concept"])]
    df = df.sort_values(["ticker", "item", "start", "end", "filed", "pri"])
    df = df.drop_duplicates(["ticker", "item", "start", "end"], keep="first")
    df = df.drop(columns=["pri"])
    df.to_csv(os.path.join(ROOT, "data", "fundamentals.csv.gz"), index=False, compression="gzip")

    import yfinance as yf
    sp = []
    for t in u["ticker"]:
        try:
            s = yf.Ticker(t.replace(".", "-")).splits
            for d, r in s.items():
                sp.append({"ticker": t, "date": pd.Timestamp(d).tz_localize(None).date(), "ratio": float(r)})
        except Exception:  # noqa: BLE001
            pass
    pd.DataFrame(sp, columns=["ticker", "date", "ratio"]).to_csv(
        os.path.join(ROOT, "data", "splits.csv.gz"), index=False, compression="gzip")
    print(f"tickers={df.ticker.nunique()} rows={len(df)} missing={len(missing)} {missing[:30]} splits={len(sp)}")


if __name__ == "__main__":
    main()
