"""Daily self-check: look for bugs in the paper books before anyone trusts them.

Writes state/selfcheck.json. Each issue is a plain sentence. The dashboard counts
open issues (plus unchecked items in docs/BUGS.md) toward the go-live criteria,
so real money is never suggested while something is unexplained.

Checks
  1. every book is marked to the latest trading day, no missing or duplicate days since it went live
  2. equity reconciles: cash + positions x close (+ option value) = recorded equity
  3. no unintended borrowing: gross exposure <= 1.05 x equity (trader book: shorts allowed, 1.5x)
  4. every held ticker has a price on the latest day
  5. no one-day equity jump bigger than the book could plausibly make
  6. the factor book's targets contain no ETFs (a leveraged ETF slipped in once, 2026-12-15)
  7. the factor generator ran today
"""
from __future__ import annotations

import glob
import json
import os

import numpy as np

from .data import ETFS, ROOT, load_panel

GROSS = {"trader": 1.5, "lowvol": 1.6}  # lowvol borrows 0.5x by design (quantlab/books.py)
JUMP = {"aggr": 0.35, "aggr_vt": 0.35}  # 3x ETF can move ~±30% on a crash day
LIVE_FROM = "2026-12-15"


def run() -> dict:
    p = load_panel()
    idx = p.close.index
    last = idx[-1]
    issues, checked = [], 0
    feed = []  # the data feed is behind (Yahoo late), not a bug in the books
    for f in sorted(glob.glob(os.path.join(ROOT, "state", "books", "*.json"))):
        if f.endswith("summary.json"):
            continue
        b = json.load(open(f))
        k = b["key"]
        hist = b.get("hist", [])
        checked += 1
        if not hist:
            issues.append(f"{k}: no history"); continue
        dates = [h["date"] for h in hist]
        if b.get("last", "") > f"{last:%Y-%m-%d}":
            feed.append(f"{k}: marked to {b.get('last')}, data feed ends {last:%Y-%m-%d}")
            continue  # the books are ahead of a late feed, nothing to reconcile today
        if b.get("last") != f"{last:%Y-%m-%d}":
            issues.append(f"{k}: marked to {b.get('last')}, latest trading day is {last:%Y-%m-%d}")
        if len(set(dates)) != len(dates):
            issues.append(f"{k}: duplicate dates in history")
        lf = b.get("live_from") or LIVE_FROM
        want = [f"{d:%Y-%m-%d}" for d in idx if f"{d:%Y-%m-%d}" >= lf and d <= last]
        missing = sorted(set(want) - set(dates))
        if missing:
            issues.append(f"{k}: missed live days {missing[:5]}")
        # reconcile
        px = p.close.loc[last]
        val, gross = b["cash"], 0.0
        for t, pos in b.get("pos", {}).items():
            c = px.get(t, np.nan)
            if not np.isfinite(c):
                issues.append(f"{k}: no price for held {t} on {last:%Y-%m-%d}"); continue
            val += pos["qty"] * c
            gross += abs(pos["qty"] * c)
        o = b.get("opt")
        if o:
            val -= o.get("value", 0) * 100 * o.get("n", 1)
        eq = hist[-1]["equity"]
        if hist[-1]["date"] == f"{last:%Y-%m-%d}" and abs(val - eq) > 0.005 * max(eq, 1):
            issues.append(f"{k}: equity {eq:,.2f} does not match cash + positions {val:,.2f}")
        if eq > 0 and gross > GROSS.get(k, 1.05) * eq:
            issues.append(f"{k}: gross exposure {gross / eq:.2f}x equity (limit {GROSS.get(k, 1.05)}x)")
        if b["cash"] < -0.01 * eq and k not in GROSS:
            issues.append(f"{k}: negative cash {b['cash']:,.2f} (borrowing)")
        eqs = [h["equity"] for h in hist if h["date"] >= lf]
        for a, c in zip(eqs, eqs[1:]):
            if a > 0 and abs(c / a - 1) > JUMP.get(k, 0.12):
                issues.append(f"{k}: one-day equity move {c / a - 1:+.1%} since going live, check fills"); break
    # factor book (quantlab/trader.py)
    acct_path = os.path.join(ROOT, "state", "paper_account.json")
    if os.path.exists(acct_path):
        a = json.load(open(acct_path)); checked += 1
        hd = [h["date"] for h in a.get("history", [])]
        if len(set(hd)) != len(hd):
            issues.append("factor: duplicate dates in history")
        if hd != sorted(hd):
            issues.append("factor: history is not in date order")
        hd = sorted(set(hd))
        if hd and hd[-1] > f"{last:%Y-%m-%d}":
            feed.append(f"factor: marked to {hd[-1]}, data feed ends {last:%Y-%m-%d}")
        elif hd and hd[-1] != f"{last:%Y-%m-%d}":
            issues.append(f"factor: marked to {hd[-1]}, latest trading day is {last:%Y-%m-%d}")
        if hd:
            want = [f"{d:%Y-%m-%d}" for d in idx if hd[0] <= f"{d:%Y-%m-%d}" <= min(hd[-1], f"{last:%Y-%m-%d}")]
            missing = sorted(set(want) - set(hd))
            if missing:
                issues.append(f"factor: missed days {missing[:5]}")
        px = p.close.loc[last]
        val = a["cash"] + sum(q * px.get(t, np.nan) for t, q in a.get("positions", {}).items())
        h_last = max(a.get("history", []), key=lambda h: h["date"], default=None)
        if h_last and h_last["date"] == f"{last:%Y-%m-%d}" and abs(val - h_last["equity"]) > 0.005 * val:
            issues.append(f"factor: equity {h_last['equity']:,.2f} does not match cash + positions {val:,.2f}")
    # event-driven account (quantlab/event_book.py, another thread): positions are a list
    ev_path = os.path.join(ROOT, "state", "events", "book.json")
    if os.path.exists(ev_path):
        e = json.load(open(ev_path)); checked += 1
        eh = e.get("history", [])
        ed = [h["date"] for h in eh]
        if ed != sorted(set(ed)):
            issues.append("events: history has duplicate or out-of-order dates")
        ed = sorted(set(ed))
        if ed and ed[-1] > f"{last:%Y-%m-%d}":
            feed.append(f"events: marked to {ed[-1]}, data feed ends {last:%Y-%m-%d}")
        elif ed:
            if ed[-1] != f"{last:%Y-%m-%d}":
                issues.append(f"events: marked to {ed[-1]}, latest trading day is {last:%Y-%m-%d}")
            lf = e.get("live_from") or ed[0]
            want = [f"{d:%Y-%m-%d}" for d in idx if lf <= f"{d:%Y-%m-%d}" <= ed[-1]]
            missing = sorted(set(want) - set(ed))
            if missing:
                issues.append(f"events: missed days {missing[:5]}")
            px = p.close.loc[last]
            eq = max(eh, key=lambda h: h["date"])["equity"]
            if ed[-1] == f"{last:%Y-%m-%d}":
                vals = [pos["side"] * pos["shares"] * px.get(pos["ticker"], np.nan) for pos in e.get("positions", [])]
                if all(np.isfinite(v) for v in vals):
                    val = e["cash"] + sum(vals)
                    if abs(val - eq) > 0.005 * max(eq, 1):
                        issues.append(f"events: equity {eq:,.2f} does not match cash + positions {val:,.2f}")
            start = e.get("start") or (eh[0]["equity"] if eh else 0)
            peak = max([start] + [h["equity"] for h in eh])
            if peak and eq < 0.75 * peak:
                issues.append(f"events: drawdown {eq / peak - 1:.1%} is past the 25% limit")
    # factor book targets
    tg = sorted(glob.glob(os.path.join(ROOT, "state", "targets_*.json")))
    if tg:
        t = json.load(open(tg[-1]))
        names = t.get("targets") or t.get("weights") or t
        names = list(names) if isinstance(names, (dict, list)) else []
        names = [n if isinstance(n, str) else n.get("ticker", "") for n in names]
        bad = [n for n in names if n in ETFS and n not in ("SPY", "BIL")]
        if bad:
            issues.append(f"factor targets {os.path.basename(tg[-1])} contain ETFs {bad}")
    daily = os.path.join(ROOT, "state", "mining", "daily.json")
    if os.path.exists(daily):
        d = json.load(open(daily))
        if not d or d[-1]["date"] < f"{last:%Y-%m-%d}":
            issues.append(f"factor generator did not run for {last:%Y-%m-%d}")
    # The 3x books were chosen on a synthetic 3x QQQ (backtest/leverage). Check it still tracks real TQQQ.
    if {"QQQ", "TQQQ", "BIL"} <= set(p.close.columns):
        r = p.close[["QQQ", "TQQQ", "BIL"]].pct_change(fill_method=None).dropna().tail(63)
        if len(r) >= 15:
            syn = 3 * r["QQQ"] - 2 * r["BIL"] - 0.0285 / 252
            # Log gap per day; one-off close-timing pairs (e.g. 2026-11-20/23: +1.1% then -1.8%) cancel out
            # over 63 days but can sit alone at the edge of a 21-day window. Since 2010 the 21-day gap was
            # within 2% in 99.8% of windows, so alert on a persistent 63-day drift or a large 21-day one.
            lg = np.log1p(r["TQQQ"]) - np.log1p(syn)
            g21, g63 = float(lg.tail(21).sum()), float(lg.sum())
            tq = {"days": len(r), "gap21": round(g21, 4), "gap63": round(g63, 4),
                  "synthetic21": round(float((1 + syn.tail(21)).prod() - 1), 4),
                  "tqqq21": round(float((1 + r["TQQQ"].tail(21)).prod() - 1), 4)}
            if abs(g63) > 0.02 or abs(g21) > 0.04:
                issues.append(f"real TQQQ vs synthetic 3x QQQ: {g21:+.1%} over 21 days, {g63:+.1%} over {len(r)} days: recheck backtest/leverage")
        else:
            tq = None
    else:
        tq = None
    out = {"asof": f"{last:%Y-%m-%d}", "tqqq_check": tq, "books_checked": checked, "issues": issues, "feed_behind": feed}
    with open(os.path.join(ROOT, "state", "selfcheck.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return out


if __name__ == "__main__":
    run()
