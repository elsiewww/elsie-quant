"""Daily feed of new quant papers (arXiv q-fin), filtered for testable trading ideas.

Runs in GitHub Actions (the Claude sandbox cannot reach arXiv). Writes
reports/papers/YYYY-MM-DD.md with new papers since the last run and keeps
state/papers/seen.csv so a paper is listed once. A daily Claude task reads the newest
file, turns 1-3 testable ideas into families in quantlab/strategies.py (or factors in
quantlab/gen.py) and runs the gates.

usage: python -m quantlab.papers [--days 7] [--max 200]
"""
from __future__ import annotations

import argparse
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import pandas as pd

from .data import ROOT

API = "https://export.arxiv.org/api/query?"
CATS = ["q-fin.PM", "q-fin.TR", "q-fin.ST", "q-fin.CP", "q-fin.GN"]
NS = {"a": "http://www.w3.org/2005/Atom"}
SEEN = os.path.join(ROOT, "state", "papers", "seen.csv")
OUTDIR = os.path.join(ROOT, "reports", "papers")

# score words: a paper that names an asset class we can trade AND a testable signal
TRADABLE = r"\b(etf|etfs|s&p ?500|spy|nasdaq|qqq|equit(y|ies)|stock|stocks|sector|treasur|bond|vix|futures|cross-section|cross-asset|leveraged)\b"
SIGNAL = (r"\b(momentum|reversal|anomal|factor|predict|return predictab|timing|trend|volatility[- ]managed|"
          r"seasonal|calendar|overnight|drift|carry|value|quality|profitab|accrual|earnings|announcement|"
          r"sentiment|news|flow|option[- ]implied|variance risk premium|skew|liquidity|alpha)\w*")
NOISE = r"\b(crypto|bitcoin|blockchain|insurance|actuarial|mortgage|pension|esg rating)\b"


def fetch(cat, start=0, n=100):
    q = urllib.parse.urlencode({"search_query": f"cat:{cat}", "sortBy": "submittedDate",
                                "sortOrder": "descending", "start": start, "max_results": n})
    req = urllib.request.Request(API + q, headers={"User-Agent": "elsie-quant-paper-feed/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        root = ET.fromstring(r.read())
    out = []
    for e in root.findall("a:entry", NS):
        out.append(dict(
            id=e.findtext("a:id", namespaces=NS).rsplit("/", 1)[-1],
            title=" ".join(e.findtext("a:title", namespaces=NS).split()),
            summary=" ".join(e.findtext("a:summary", namespaces=NS).split()),
            published=e.findtext("a:published", namespaces=NS)[:10],
            cat=cat))
    return out


def score(p):
    t = (p["title"] + " " + p["summary"]).lower()
    s = len(re.findall(TRADABLE, t)) + 2 * len(re.findall(SIGNAL, t))
    if re.search(r"\b(sharpe|annuali[sz]ed|out-of-sample|backtest)\w*", t):
        s += 3
    if re.search(NOISE, t):
        s -= 5
    return s


def main(days=7, maxn=200):
    os.makedirs(OUTDIR, exist_ok=True)
    os.makedirs(os.path.dirname(SEEN), exist_ok=True)
    seen = set(pd.read_csv(SEEN)["id"].str.split("v").str[0]) if os.path.exists(SEEN) else set()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    rows = {}
    for c in CATS:
        try:
            for p in fetch(c, 0, min(maxn, 100)):
                if p["published"] >= since:
                    rows.setdefault(p["id"].split("v")[0], p)
        except Exception as e:  # noqa: BLE001
            print("fetch failed", c, type(e).__name__, e)
        time.sleep(3.5)  # arXiv API etiquette: one request every 3 s
    new = [p for k, p in rows.items() if k not in seen]
    for p in new:
        p["score"] = score(p)
    new.sort(key=lambda p: -p["score"])
    today = datetime.now(timezone.utc).date().isoformat()
    L = [f"# 新论文 {today}", "", f"arXiv {', '.join(CATS)}，{since} 以后提交、以前没列过的：{len(new)} 篇。"
         "按“可交易资产 + 可测信号”打分排序，分数 ≥ 6 的值得复现。", ""]
    for p in new:
        L += [f"## [{p['score']}] {p['title']}", f"{p['published']} · {p['cat']} · https://arxiv.org/abs/{p['id']}", "",
              p["summary"][:1200], ""]
    with open(os.path.join(OUTDIR, f"{today}.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    add = pd.DataFrame([{"id": p["id"], "published": p["published"], "score": p["score"], "title": p["title"],
                         "listed": today} for p in new])
    if len(add):
        old = pd.read_csv(SEEN) if os.path.exists(SEEN) else pd.DataFrame()
        pd.concat([old, add], ignore_index=True).to_csv(SEEN, index=False)
    print(f"{len(new)} new papers, {sum(p['score'] >= 6 for p in new)} scored >= 6")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max", type=int, default=100)
    a = ap.parse_args()
    main(a.days, a.max)
