"""Event calendars for quantlab/events.py. Runs on GitHub Actions (sandbox can't reach these hosts).

  data/earnings_dates.csv.gz   ticker, accepted   SEC 8-K filings with item 2.02 (results of operations)
  data/macro_dates.csv         date, kind         fomc (Fed calendar pages), cpi (BLS release archive)
  data/macro_prices.csv.gz     long OHLCV         yen, 10y yield, oil, Nikkei, China ETFs, bitcoin (Yahoo)

usage: python data/download_events.py [--skip-sec] [--skip-macro] [--skip-prices]
Each part logs and carries on if a host refuses; the study works with whatever exists.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "data")
UA = os.environ.get("SEC_USER_AGENT", "quant-research-bot research-bot@users.noreply.github.com")
MACRO_TICKERS = ["JPY=X", "^TNX", "CL=F", "^N225", "FXI", "KWEB", "^HSI", "BTC-USD", "DX-Y.NYB", "NVDA", "SOXX"]
MONTHS = "January February March April May June July August September October November December".split()


def get(url: str, ua: str = UA, tries: int = 3) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=30) as r:
                b = r.read()
                return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"failed {url}")


def sec_earnings(since: str = "2009-06-01"):
    tickers = pd.read_csv(os.path.join(ROOT, "config", "universe.csv"))["ticker"].tolist()
    m = json.loads(get("https://www.sec.gov/files/company_tickers.json"))
    cik = {v["ticker"].upper().replace(".", "-"): int(v["cik_str"]) for v in m.values()}
    rows, missing, errors = [], [], 0

    def scan(block: dict, t: str):
        for form, items, acc in zip(block.get("form", []), block.get("items", []),
                                    block.get("acceptanceDateTime", [])):
            if form.startswith("8-K") and "2.02" in (items or "") and acc[:10] >= since:
                rows.append((t, acc))

    for i, t in enumerate(tickers):
        c = cik.get(t.upper())
        if c is None:
            missing.append(t); continue
        try:
            sub = json.loads(get(f"https://data.sec.gov/submissions/CIK{c:010d}.json"))
            scan(sub["filings"]["recent"], t)
            for fobj in sub["filings"].get("files", []):
                if fobj.get("filingTo", "9999") < since:
                    continue
                time.sleep(0.12)
                scan(json.loads(get(f"https://data.sec.gov/submissions/{fobj['name']}")), t)
        except Exception as e:  # noqa: BLE001
            errors += 1
            print("sec error", t, type(e).__name__, str(e)[:80])
        time.sleep(0.12)
        if i % 100 == 0:
            print(f"sec {i}/{len(tickers)} rows={len(rows)}", flush=True)
    df = pd.DataFrame(rows, columns=["ticker", "accepted"]).drop_duplicates()
    # acceptanceDateTime is UTC ("...Z"); convert to New York wall time for the before/after-close split
    ts = pd.to_datetime(df["accepted"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
    df["accepted"] = ts.dt.strftime("%Y-%m-%d %H:%M:%S")
    df.sort_values(["ticker", "accepted"]).to_csv(os.path.join(HERE, "earnings_dates.csv.gz"), index=False,
                                                  compression="gzip")
    print(f"earnings: {len(df)} filings, {df.ticker.nunique()} tickers, missing cik {len(missing)}, errors {errors}")
    if len(df) < 1000:
        sys.exit("too few 8-K 2.02 filings; SEC refused?")


def fomc_dates() -> list[str]:
    out = set()
    browser = "Mozilla/5.0 (research bot; " + UA + ")"
    html = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", browser).decode("utf-8", "ignore")
    for ym in re.finditer(r"(\d{4}) FOMC Meetings(.*?)(?=\d{4} FOMC Meetings|$)", html, re.S):
        year, block = int(ym.group(1)), ym.group(2)
        for mm in re.finditer(r"fomc-meeting__month[^>]*>\s*<strong>([A-Za-z/]+)</strong>.*?"
                              r"fomc-meeting__date[^>]*>\s*([\d\-]+)", block, re.S):
            mon = mm.group(1).split("/")[-1]
            day = mm.group(2).split("-")[-1]
            mi = [m[:3] for m in MONTHS].index(mon[:3]) + 1
            # a "Jan/Feb" meeting ending on day 1 belongs to the second month
            out.add(f"{year}-{mi:02d}-{int(day):02d}")
    for year in range(2009, 2021):
        try:
            h = get(f"https://www.federalreserve.gov/monetarypolicy/fomchistorical{year}.htm", browser)
        except Exception as e:  # noqa: BLE001
            print("fomc hist", year, e); continue
        h = h.decode("utf-8", "ignore")
        for mm in re.finditer(r"(" + "|".join(MONTHS) + r")(?:/(" + "|".join(MONTHS) + r"))?\s+(\d{1,2})"
                              r"(?:-(\d{1,2}))?\s*(?:\(unscheduled\)\s*)?Meeting\s*-\s*(\d{4})", h):
            if "unscheduled" in mm.group(0).lower():
                continue
            mon = mm.group(2) or mm.group(1)
            day = mm.group(4) or mm.group(3)
            out.add(f"{mm.group(5)}-{MONTHS.index(mon) + 1:02d}-{int(day):02d}")
        time.sleep(0.5)
    return sorted(out)


def cpi_dates() -> list[str]:
    browser = "Mozilla/5.0 (research bot; " + UA + ")"
    out = set()
    for url in ("https://www.bls.gov/bls/news-release/cpi.htm",
                "https://www.bls.gov/schedule/news_release/cpi.htm"):
        try:
            h = get(url, browser).decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            print("cpi", url, type(e).__name__, e); continue
        for m in re.finditer(r"cpi_(\d{2})(\d{2})(\d{4})\.htm", h):
            out.add(f"{m.group(3)}-{m.group(1)}-{m.group(2)}")
        # schedule page: "Jan. 13, 2027" style rows
        for m in re.finditer(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s+(20\d\d)", h):
            if "schedule" in url:
                out.add(f"{m.group(3)}-{[x[:3] for x in MONTHS].index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}")
    return sorted(out)


def macro():
    rows = []
    try:
        f = fomc_dates(); rows += [(d, "fomc") for d in f]; print("fomc", len(f), f[:2], f[-3:])
    except Exception as e:  # noqa: BLE001
        print("fomc failed", type(e).__name__, e)
    try:
        c = cpi_dates(); rows += [(d, "cpi") for d in c]; print("cpi", len(c), c[:2], c[-3:])
    except Exception as e:  # noqa: BLE001
        print("cpi failed", type(e).__name__, e)
    if rows:
        df = pd.DataFrame(rows, columns=["date", "kind"])
        df = df[df.date >= "2008-01-01"].drop_duplicates().sort_values(["kind", "date"])
        df.to_csv(os.path.join(HERE, "macro_dates.csv"), index=False)


def macro_prices():
    import yfinance as yf
    df = yf.download(MACRO_TICKERS, start="2008-01-01", auto_adjust=True, group_by="ticker",
                     progress=False, threads=True)
    frames = []
    for t in MACRO_TICKERS:
        if t not in df.columns.get_level_values(0):
            print("no data", t); continue
        s = df[t].dropna(how="all").rename(columns=str.lower).reset_index().rename(columns={"Date": "date"})
        s["ticker"] = t
        frames.append(s[["date", "ticker", "open", "high", "low", "close", "volume"]])
    out = pd.concat(frames)
    out.to_csv(os.path.join(HERE, "macro_prices.csv.gz"), index=False, float_format="%.6g", compression="gzip")
    print("macro prices", out.ticker.nunique(), out.date.max())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-sec", action="store_true")
    ap.add_argument("--skip-macro", action="store_true")
    ap.add_argument("--skip-prices", action="store_true")
    a = ap.parse_args()
    if not a.skip_macro:
        macro()
    if not a.skip_prices:
        macro_prices()
    if not a.skip_sec:
        sec_earnings()
