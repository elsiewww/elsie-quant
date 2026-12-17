"""Paper library, discussion feed and open-source strategy library.

Runs daily in GitHub Actions (the Claude sandbox cannot reach most of these hosts).

Sources, all through public APIs or feeds meant for machines:
  papers       arXiv API (q-fin), OpenAlex API (journals, SSRN and NBER working papers it
               indexes), Semantic Scholar API (optional, rate limited)
  discussions  RSS of Quantpedia and Alpha Architect (practitioner write-ups of papers)
  strategies   GitHub search API: well-starred open-source strategy / backtest repos

Google Scholar has no API and its terms forbid automated queries, so it is not scraped;
OpenAlex and Semantic Scholar cover the same literature. SSRN has no API either; its
papers come in through OpenAlex.

Copyright: a full PDF is stored only when the paper carries an open licence that allows
redistribution (CC BY, CC BY-SA, CC BY-NC, CC0, public domain) as reported by OpenAlex or
arXiv. Everything else keeps the link, metadata and abstract only. Repos are indexed by
name, licence and description; no code is copied.

Files:
  library/papers.jsonl         one paper per line (id = DOI or arXiv id)
  library/discussions.jsonl    one post per line
  library/repos.jsonl          one repo per line
  library/pdf/<id>.pdf         openly licensed full texts only
  reports/LIBRARY.md           daily summary

usage: python -m quantlab.library update [--days 7]
       python -m quantlab.library search "vix timing leveraged"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from .data import ROOT
from .papers import NOISE, SIGNAL, TRADABLE, score as score_text

LIB = os.path.join(ROOT, "library")
PAPERS = os.path.join(LIB, "papers.jsonl")
DISC = os.path.join(LIB, "discussions.jsonl")
REPOS = os.path.join(LIB, "repos.jsonl")
PDF = os.path.join(LIB, "pdf")
REPORT = os.path.join(ROOT, "reports", "LIBRARY.md")
UA = {"User-Agent": "elsie-quant-library/1.0 (research index)"}
OPEN = re.compile(r"^(cc-by|cc-by-sa|cc-by-nc|cc-by-nc-sa|cc0|public-domain|publicdomain)", re.I)
PDF_MAX = 12 * 1024 * 1024
PDF_PER_RUN = 15

TOPICS = ["return predictability stock market", "momentum strategy returns", "factor investing anomalies",
          "volatility timing equity", "trend following futures", "ETF trading strategy",
          "variance risk premium", "market timing out-of-sample", "cross-section of expected returns",
          "leveraged ETF", "sector rotation", "earnings announcement drift", "options implied volatility returns",
          "machine learning asset pricing", "news sentiment stock returns"]

TAGS = {
    "momentum": r"momentum|trend[- ]following|time[- ]series momentum",
    "reversal": r"reversal|mean[- ]reversion",
    "volatility": r"volatility|vix|variance risk",
    "value_quality": r"\bvalue\b|quality|profitab|accrual|book[- ]to[- ]market",
    "seasonal": r"seasonal|calendar|turn[- ]of[- ]the[- ]month|overnight|intraday|halloween",
    "macro_xasset": r"cross[- ]asset|macro|bond|treasur|commodit|currenc|carry",
    "sentiment_news": r"sentiment|news|text|twitter|reddit|attention",
    "options": r"option|implied|skew",
    "ml": r"machine learning|neural|deep learning|transformer|llm|large language",
    "etf_leverage": r"\betf|leveraged",
    "event": r"earnings|announcement|merger|ipo|buyback|insider|13f|filing",
}


def _get(url, timeout=60, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _load(path, key):
    out = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                if line.strip():
                    d = json.loads(line)
                    out[d[key]] = d
    return out


def _save(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for d in rows:
            f.write(json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n")


GOOD_VENUE = re.compile(r"journal of finance|financial economics|review of financial studies|financial and quantitative|"
                        r"management science|review of finance|journal of portfolio management|financial analysts journal|"
                        r"ssrn|nber|national bureau|journal of empirical finance|journal of banking|quantitative finance", re.I)


def rank(title, abstract, venue, src):
    """Keyword score capped so repetition can't dominate, plus a boost for arXiv q-fin,
    SSRN, NBER and established finance journals."""
    s = min(score_text({"title": title, "summary": abstract}), 15)
    if src == "arxiv" or GOOD_VENUE.search(venue or ""):
        s += 4
    return s


def tags_of(text):
    t = text.lower()
    return sorted(k for k, rx in TAGS.items() if re.search(rx, t))


def _paper(pid, src, title, abstract, date, url, authors=(), venue="", pdf_url=None, licence=None):
    title = " ".join((title or "").split())
    abstract = " ".join((abstract or "").split())[:1500]
    d = dict(id=pid, sources=[src], title=title, abstract=abstract, date=date or "", url=url,
             authors=list(authors)[:6], venue=venue or "", pdf_url=pdf_url, licence=licence)
    d["score"] = rank(title, abstract, venue or "", src)
    d["tags"] = tags_of(title + " " + abstract)
    return d


# ---------------- papers ----------------
def from_arxiv(days):
    ns = {"a": "http://www.w3.org/2005/Atom"}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    out = []
    for cat in ["q-fin.PM", "q-fin.TR", "q-fin.ST", "q-fin.CP", "q-fin.GN", "q-fin.RM"]:
        q = urllib.parse.urlencode({"search_query": f"cat:{cat}", "sortBy": "submittedDate",
                                    "sortOrder": "descending", "max_results": 100})
        try:
            root = ET.fromstring(_get("https://export.arxiv.org/api/query?" + q))
        except Exception as e:  # noqa: BLE001
            print("arxiv failed", cat, type(e).__name__)
            continue
        for e in root.findall("a:entry", ns):
            aid = e.findtext("a:id", namespaces=ns).rsplit("/", 1)[-1].split("v")[0]
            date = e.findtext("a:published", namespaces=ns)[:10]
            if date < since:
                continue
            au = [a.findtext("a:name", namespaces=ns) for a in e.findall("a:author", ns)]
            out.append(_paper(f"arxiv:{aid}", "arxiv", e.findtext("a:title", namespaces=ns),
                              e.findtext("a:summary", namespaces=ns), date, f"https://arxiv.org/abs/{aid}",
                              au, "arXiv " + cat, pdf_url=f"https://arxiv.org/pdf/{aid}"))
        time.sleep(3.5)
    return out


def _openalex_abstract(inv):
    if not inv:
        return ""
    pos = sorted((p, w) for w, ps in inv.items() for p in ps)
    return " ".join(w for _, w in pos)


def from_openalex(days):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    out = []
    for q in TOPICS:
        params = {"search": q, "filter": f"from_publication_date:{since},type:article|preprint",
                  "sort": "publication_date:desc", "per-page": 50}
        key = os.environ.get("OPENALEX_API_KEY")
        if key:
            params["api_key"] = key
        try:
            res = json.loads(_get("https://api.openalex.org/works?" + urllib.parse.urlencode(params)))
        except Exception as e:  # noqa: BLE001
            print("openalex failed", q, type(e).__name__)
            continue
        for w in res.get("results", []):
            doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
            ids = w.get("ids") or {}
            arx = None
            for loc in w.get("locations") or []:
                u = (loc.get("landing_page_url") or "")
                m = re.search(r"arxiv\.org/abs/([\d.]+)", u)
                if m:
                    arx = m.group(1)
            pid = f"arxiv:{arx}" if arx else (f"doi:{doi}" if doi else "openalex:" + ids.get("openalex", "").rsplit("/", 1)[-1])
            oa = w.get("best_oa_location") or {}
            src = (w.get("primary_location") or {}).get("source") or {}
            au = [a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])]
            out.append(_paper(pid, "openalex", w.get("title"), _openalex_abstract(w.get("abstract_inverted_index")),
                              w.get("publication_date"), w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url"),
                              au, src.get("display_name", ""), oa.get("pdf_url"), oa.get("license")))
        time.sleep(0.5)
    return out


def from_semantic_scholar(days):
    year = datetime.now(timezone.utc).year
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    out = []
    for q in TOPICS[:8]:
        params = {"query": q, "fields": "title,abstract,publicationDate,venue,externalIds,openAccessPdf,authors,url",
                  "publicationDateOrYear": f"{since}:", "limit": 40, "fieldsOfStudy": "Economics,Business"}
        h = {"x-api-key": os.environ["S2_API_KEY"]} if os.environ.get("S2_API_KEY") else None
        try:
            res = json.loads(_get("https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode(params), headers=h))
        except Exception as e:  # noqa: BLE001
            print("semantic scholar failed", q, type(e).__name__)
            time.sleep(3)
            continue
        for p in res.get("data", []) or []:
            ex = p.get("externalIds") or {}
            pid = (f"arxiv:{ex['ArXiv']}" if ex.get("ArXiv") else f"doi:{ex['DOI'].lower()}" if ex.get("DOI")
                   else f"s2:{p['paperId']}")
            oa = p.get("openAccessPdf") or {}
            out.append(_paper(pid, "semanticscholar", p.get("title"), p.get("abstract"), p.get("publicationDate") or str(year),
                              p.get("url"), [a.get("name", "") for a in p.get("authors") or []], p.get("venue"),
                              oa.get("url"), (oa.get("license") or None)))
        time.sleep(3)  # shared keyless pool
    return out


def merge(lib, new, today):
    added = []
    for p in new:
        if not p["title"]:
            continue
        old = lib.get(p["id"])
        if old is None:
            p["added"] = today
            p["tested"] = None
            p["stored_pdf"] = None
            lib[p["id"]] = p
            added.append(p)
        else:
            old["sources"] = sorted(set(old["sources"]) | set(p["sources"]))
            for k in ("abstract", "pdf_url", "licence", "venue"):
                if not old.get(k) and p.get(k):
                    old[k] = p[k]
            old["score"] = rank(old["title"], old["abstract"], old.get("venue", ""), old["sources"][0])
            old["tags"] = tags_of(old["title"] + " " + old["abstract"])
    return added


def store_pdfs(lib):
    os.makedirs(PDF, exist_ok=True)
    n = 0
    for p in sorted(lib.values(), key=lambda p: -p["score"]):
        if n >= PDF_PER_RUN:
            break
        if p.get("stored_pdf") or not p.get("pdf_url") or not p.get("licence") or not OPEN.match(p["licence"]):
            continue
        if p["score"] < 15:          # arXiv/good venue plus strong keyword match
            continue
        name = re.sub(r"[^A-Za-z0-9._-]", "_", p["id"]) + ".pdf"
        try:
            data = _get(p["pdf_url"], timeout=90)
        except Exception as e:  # noqa: BLE001
            print("pdf failed", p["id"], type(e).__name__)
            continue
        if not data.startswith(b"%PDF") or len(data) > PDF_MAX:
            continue
        with open(os.path.join(PDF, name), "wb") as f:
            f.write(data)
        p["stored_pdf"] = f"library/pdf/{name}"
        n += 1
        time.sleep(1)
    return n


def seed_tested(lib, today):
    """Papers our strategy families already reproduce, so the library knows what was tested."""
    try:
        from .strategies import SOURCES
    except Exception:  # noqa: BLE001
        return
    for fam, ref in SOURCES.items():
        pid = "ref:" + re.sub(r"[^a-z0-9]+", "-", ref.lower()).strip("-")[:80]
        if pid not in lib:
            lib[pid] = dict(id=pid, sources=["strategies.py"], title=ref, abstract="", date="", url=None, authors=[],
                            venue="", pdf_url=None, licence=None, score=0, tags=tags_of(ref + " " + fam),
                            added=today, tested=None, stored_pdf=None)
        lib[pid]["tested"] = fam


# ---------------- discussions ----------------
FEEDS = {"Quantpedia": "https://quantpedia.com/feed/", "Alpha Architect": "https://alphaarchitect.com/feed/"}


def from_feeds():
    out = []
    for name, url in FEEDS.items():
        try:
            root = ET.fromstring(_get(url))
        except Exception as e:  # noqa: BLE001
            print("feed failed", name, type(e).__name__)
            continue
        for it in root.iter("item"):
            link = it.findtext("link") or ""
            desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
            desc = " ".join(desc.split())[:600]
            try:
                date = datetime.strptime((it.findtext("pubDate") or "")[:25].strip(), "%a, %d %b %Y %H:%M:%S").date().isoformat()
            except ValueError:
                date = ""
            refs = sorted(set(re.findall(r"arxiv\.org/abs/([\d.]+)", desc)) | set(re.findall(r"ssrn\.com/abstract=(\d+)", desc)))
            out.append(dict(id=link, site=name, title=" ".join((it.findtext("title") or "").split()), date=date,
                            summary=desc, tags=tags_of((it.findtext("title") or "") + " " + desc), refs=refs))
    return out


# ---------------- strategy repos ----------------
REPO_QUERIES = ["topic:algorithmic-trading stars:>300", "topic:quantitative-finance stars:>300",
                "topic:backtesting stars:>200", "topic:quant stars:>300", "topic:factor-investing stars:>50",
                "topic:trading-strategies stars:>200", "trading strategy backtest in:name,description stars:>500",
                "momentum strategy in:name,description stars:>100", "asset allocation in:name,description stars:>200"]


def from_github():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    h = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {tok}"} if tok else {})}
    out = {}
    for q in REPO_QUERIES:
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": q, "sort": "stars", "order": "desc", "per_page": 50})
        try:
            res = json.loads(_get(url, headers=h))
        except Exception as e:  # noqa: BLE001
            print("github failed", q, type(e).__name__)
            time.sleep(7)
            continue
        for r in res.get("items", []):
            lic = (r.get("license") or {}).get("spdx_id")
            desc = (r.get("description") or "")[:300]
            out[r["full_name"]] = dict(id=r["full_name"], url=r["html_url"], stars=r["stargazers_count"], licence=lic,
                                       language=r.get("language"), topics=r.get("topics", [])[:12], description=desc,
                                       pushed=(r.get("pushed_at") or "")[:10], archived=r.get("archived", False),
                                       tags=tags_of(desc + " " + " ".join(r.get("topics", []))))
        time.sleep(7)  # search API: 10 requests / minute
    return list(out.values())


# ---------------- report and search ----------------
def report(lib, disc, repos, added_p, added_d, today, npdf):
    L = [f"# 论文库和策略库 {today}", "",
         f"论文 {len(lib)} 篇（今天新增 {len(added_p)}，全文 {sum(1 for p in lib.values() if p.get('stored_pdf'))} 篇，"
         f"今天存了 {npdf} 篇开放许可的全文），讨论 {len(disc)} 条（新增 {len(added_d)}），开源策略仓库 {len(repos)} 个。",
         f"已复现过的论文 {sum(1 for p in lib.values() if p.get('tested'))} 篇。检索：`python -m quantlab.library search \"关键词\"`。",
         "", "## 今天新增、分数最高的论文", ""]
    for p in sorted(added_p, key=lambda p: -p["score"])[:20]:
        L += [f"- [{p['score']}] {p['title']} · {p['date']} · {p.get('venue','')} · {p['url']} · {','.join(p['tags'])}"
              + (" · 全文已存" if p.get("stored_pdf") else "")]
    L += ["", "## 新的讨论", ""]
    for d in sorted(added_d, key=lambda d: d["date"], reverse=True)[:15]:
        L += [f"- {d['date']} {d['site']}：{d['title']} · {d['id']}"]
    L += ["", "## 开源策略仓库（星数前 30）", "", "| 仓库 | 星 | 许可 | 语言 | 标签 |", "|---|---|---|---|---|"]
    for r in sorted(repos.values(), key=lambda r: -r["stars"])[:30]:
        L += [f"| [{r['id']}]({r['url']}) | {r['stars']} | {r['licence'] or '无'} | {r['language'] or ''} | {','.join(r['tags'])} |"]
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w") as f:
        f.write("\n".join(L) + "\n")


def update(days=7, sources=("arxiv", "openalex", "s2", "feeds", "github")):
    today = datetime.now(timezone.utc).date().isoformat()
    lib, disc, repos = _load(PAPERS, "id"), _load(DISC, "id"), _load(REPOS, "id")
    new = []
    if "arxiv" in sources:
        new += from_arxiv(days)
    if "openalex" in sources:
        new += from_openalex(days)
    if "s2" in sources:
        new += from_semantic_scholar(days)
    added_p = merge(lib, new, today)
    seed_tested(lib, today)
    npdf = store_pdfs(lib) if new else 0
    added_d = []
    if "feeds" in sources:
        for d in from_feeds():
            if d["id"] and d["id"] not in disc:
                d["added"] = today
                disc[d["id"]] = d
                added_d.append(d)
    if "github" in sources:
        for r in from_github():
            r["first_seen"] = repos.get(r["id"], {}).get("first_seen", today)
            r["reviewed"] = repos.get(r["id"], {}).get("reviewed")
            repos[r["id"]] = r
    _save(PAPERS, sorted(lib.values(), key=lambda p: (p.get("date") or "", p["id"]), reverse=True))
    _save(DISC, sorted(disc.values(), key=lambda d: (d.get("date") or "", d["id"]), reverse=True))
    _save(REPOS, sorted(repos.values(), key=lambda r: -r["stars"]))
    report(lib, disc, repos, added_p, added_d, today, npdf)
    print(f"papers {len(lib)} (+{len(added_p)}), pdf +{npdf}, discussions {len(disc)} (+{len(added_d)}), repos {len(repos)}")


def search(q, n=25):
    words = [w.lower() for w in q.split()]
    hits = []
    for path, kind, fields in ((PAPERS, "paper", ("title", "abstract", "venue")), (DISC, "post", ("title", "summary")),
                               (REPOS, "repo", ("id", "description"))):
        for d in _load(path, "id").values():
            text = " ".join(str(d.get(f) or "") for f in fields).lower() + " " + " ".join(d.get("tags") or []) + " " + " ".join(d.get("topics") or [])
            if all(w in text for w in words):
                hits.append((d.get("score", 0) + d.get("stars", 0) / 1000, kind, d))
    for s, kind, d in sorted(hits, key=lambda h: -h[0])[:n]:
        print(f"[{kind}] {d.get('title') or d['id']} · {d.get('date') or d.get('pushed', '')} · {d.get('url') or d['id']}"
              + (f" · tested: {d['tested']}" if d.get("tested") else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("update")
    u.add_argument("--days", type=int, default=7)
    u.add_argument("--sources", default="arxiv,openalex,s2,feeds,github")
    s = sub.add_parser("search")
    s.add_argument("q")
    a = ap.parse_args()
    if a.cmd == "update":
        update(a.days, tuple(a.sources.split(",")))
    else:
        search(a.q)
        sys.exit(0)
