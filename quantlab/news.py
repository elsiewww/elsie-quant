"""Live news archive: free feeds, timestamped, de-duplicated, searchable.

Runs on GitHub Actions every hour (workflow news.yml); the sandbox can't reach these hosts.
Archive: data/news/YYYY-MM.csv.gz, one row per item:
  published (UTC), fetched (UTC), source, tickers (space separated), title, link, id (sha1 of link/title)

Sources (all free, public RSS / Atom; titles and links only, no article bodies):
  yahoo      Yahoo Finance headlines per ticker (index ETFs, AI/semis, top S&P names; 20 per request)
  sec8k      SEC EDGAR latest 8-K filings (company + item numbers in the title)
  fed        Federal Reserve press releases (FOMC statements, minutes, speeches)
  bls        BLS latest releases (CPI, jobs, PPI)
  media      MarketWatch, CNBC, Nasdaq, Investing.com top stories

usage:
  python -m quantlab.news fetch
  python -m quantlab.news search "yen carry" [--ticker NVDA] [--since 2026-12-01] [--source fed] [--n 30]
"""
from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "data", "news")
SEC_UA = os.environ.get("SEC_USER_AGENT", "quant-research-bot research-bot@users.noreply.github.com")
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) quant-research-bot"
COLS = ["published", "fetched", "source", "tickers", "title", "link", "id"]

WATCH = ("SPY QQQ IWM DIA ^VIX ^TNX JPY=X CL=F GLD TLT SMH SOXX KWEB FXI BTC-USD "
         "NVDA AVGO AMD TSM MSFT GOOGL META AMZN AAPL ORCL TSLA MU INTC ARM PLTR NFLX "
         "JPM GS BAC XOM CVX LLY UNH BRK-B WMT COST V MA").split()
MEDIA = {
    "marketwatch": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "cnbc": "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    "cnbc_markets": "https://www.cnbc.com/id/20910258/device/rss/rss.html",
    "nasdaq": "https://www.nasdaq.com/feed/rssoutbound?category=Markets",
    "investing": "https://www.investing.com/rss/news_25.rss",
}
OFFICIAL = {
    "fed": "https://www.federalreserve.gov/feeds/press_all.xml",
    "bls": "https://www.bls.gov/feed/bls_latest.rss",
    "sec8k": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom",
}


def get(url: str, ua: str = BROWSER) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = r.read()
        return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b


def ts(s: str | None) -> str:
    if not s:
        return ""
    try:
        d = parsedate_to_datetime(s)
    except Exception:  # noqa: BLE001
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse(xml: bytes, source: str, tickers: str = "") -> list[dict]:
    root = ET.fromstring(xml)
    out = []
    atom = "{http://www.w3.org/2005/Atom}"
    for it in list(root.iter("item")) + list(root.iter(atom + "entry")):
        title = it.findtext("title") or it.findtext(atom + "title") or ""
        link = it.findtext("link") or ""
        if not link:
            le = it.find(atom + "link")
            link = le.get("href", "") if le is not None else ""
        pub = (it.findtext("pubDate") or it.findtext(atom + "updated") or it.findtext(atom + "published")
               or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue
        out.append({"published": ts(pub), "source": source, "tickers": tickers, "title": title,
                    "link": link.strip()})
    return out


def fetch() -> pd.DataFrame:
    rows, errs = [], []
    for i in range(0, len(WATCH), 20):
        chunk = WATCH[i:i + 20]
        url = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=" + ",".join(chunk) + "&region=US&lang=en-US"
        try:
            rows += parse(get(url), "yahoo", " ".join(chunk) if len(chunk) == 1 else "")
        except Exception as e:  # noqa: BLE001
            errs.append(("yahoo", type(e).__name__))
        time.sleep(1)
    # one ticker per request is slower but tags the ticker; do it for the core names only
    for t in WATCH[:30]:
        try:
            rows += parse(get(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US"),
                          "yahoo", t)
        except Exception as e:  # noqa: BLE001
            errs.append((f"yahoo:{t}", type(e).__name__))
        time.sleep(0.5)
    for name, url in {**MEDIA, **OFFICIAL}.items():
        try:
            rows += parse(get(url, SEC_UA if name == "sec8k" else BROWSER), name)
        except Exception as e:  # noqa: BLE001
            errs.append((name, type(e).__name__))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(rows, columns=["published", "source", "tickers", "title", "link"])
    df["fetched"] = now
    df["published"] = df["published"].where(df["published"] != "", now)
    df["id"] = [hashlib.sha1((l or t).encode()).hexdigest()[:16] for l, t in zip(df["link"], df["title"])]
    # same story from per-ticker and batch requests: keep one row, merge ticker tags
    df = (df.groupby("id", as_index=False)
            .agg({"published": "min", "fetched": "first", "source": "first", "title": "first", "link": "first",
                  "tickers": lambda s: " ".join(sorted({x for v in s for x in str(v).split() if x}))}))
    print(f"fetched {len(df)} unique items; errors: {errs}")
    return df[COLS]


def store(df: pd.DataFrame) -> int:
    os.makedirs(DIR, exist_ok=True)
    added = 0
    df = df.copy()
    df["month"] = df["published"].str[:7]
    for month, part in df.groupby("month"):
        path = os.path.join(DIR, f"{month}.csv.gz")
        old = pd.read_csv(path, dtype=str, keep_default_na=False) if os.path.exists(path) else pd.DataFrame(columns=COLS)
        new = part[~part["id"].isin(set(old["id"]))][COLS]
        if len(new):
            # a later fetch can add ticker tags to a known story; keep the first copy otherwise
            out = pd.concat([old, new], ignore_index=True).sort_values("published")
            out.to_csv(path, index=False, compression="gzip")
            added += len(new)
    print(f"archived {added} new items")
    return added


def load(since: str | None = None) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(DIR, "*.csv.gz")))
    if since:
        files = [f for f in files if os.path.basename(f)[:7] >= since[:7]]
    if not files:
        return pd.DataFrame(columns=COLS)
    df = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in files], ignore_index=True)
    if since:
        df = df[df["published"] >= since]
    return df


def search(q: str = "", ticker: str | None = None, since: str | None = None, source: str | None = None,
           n: int = 30) -> pd.DataFrame:
    df = load(since)
    if q:
        terms = [t.lower() for t in q.split()]
        low = df["title"].str.lower()
        m = pd.Series(True, index=df.index)
        for t in terms:
            m &= low.str.contains(re.escape(t))
        df = df[m]
    if ticker:
        t = ticker.upper()
        df = df[df["tickers"].str.split().apply(lambda xs: t in xs) | df["title"].str.contains(rf"\b{re.escape(t)}\b")]
    if source:
        df = df[df["source"] == source]
    return df.sort_values("published", ascending=False).head(n)


def recent_for(ticker: str, day: str, n: int = 3) -> list[str]:
    """Headlines for `ticker` from the archive in the 36h up to the close of `day` (UTC)."""
    lo = (pd.Timestamp(day) - pd.Timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")
    hi = (pd.Timestamp(day) + pd.Timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    df = search(ticker=ticker, since=lo, n=200)
    df = df[df["published"] <= hi]
    return df["title"].head(n).tolist()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    s = sub.add_parser("search")
    s.add_argument("q", nargs="?", default="")
    s.add_argument("--ticker"); s.add_argument("--since"); s.add_argument("--source")
    s.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    if a.cmd == "fetch":
        d = fetch()
        if len(d) < 20:
            sys.exit("too few items fetched")
        store(d)
    else:
        pd.set_option("display.width", 220); pd.set_option("display.max_colwidth", 120)
        print(search(a.q, a.ticker, a.since, a.source, a.n)[["published", "source", "tickers", "title"]].to_string(index=False))
