"""Collect everything the dashboard shows into dashboard/data.json.

Reads only files the other jobs already write (paper account, targets, factor library,
backtest outputs, market snapshot, briefs). Run after any of them:
    python dashboard/build.py
"""
from __future__ import annotations

import ast
import csv
import glob
import gzip
import json
import os
import re
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def rows(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    except Exception:
        return []


def num(x):
    try:
        return float(x)
    except Exception:
        return None


def backtest():
    daily = rows(P("reports", "screener_backtest_daily.csv"))
    curve, eq = [], {"strategy": 1.0, "SPY": 1.0, "EW": 1.0}
    for r in daily:
        d = r.get("") or r.get("date")
        for k in eq:
            v = num(r.get(k))
            if v is not None:
                eq[k] *= 1 + v
        curve.append([d, round(eq["strategy"], 4), round(eq["SPY"], 4), round(eq["EW"], 4)])
    metrics = {}
    try:
        for line in open(P("reports", "screener_backtest.txt"), encoding="utf-8"):
            m = re.match(r"^(variant \S+|strategy|SPY|EW S&P500 members)\s+(\{.*\})\s*$", line.strip())
            if m:
                metrics[m.group(1)] = ast.literal_eval(m.group(2))
    except Exception:
        pass
    # metrics straight from the daily curve so numbers and chart always agree
    import math
    computed = {}
    for i, k in ((1, "strategy"), (2, "SPY"), (3, "EW")):
        ser = [c[i] for c in curve]
        if len(ser) < 2:
            continue
        rets = [ser[j] / ser[j - 1] - 1 for j in range(1, len(ser))]
        yrs = len(rets) / 252
        mu = sum(rets) / len(rets)
        sd = math.sqrt(sum((x - mu) ** 2 for x in rets) / (len(rets) - 1))
        peak, mdd = 0, 0
        for v in ser:
            peak = max(peak, v); mdd = min(mdd, v / peak - 1)
        computed[k] = {"cagr": ser[-1] ** (1 / yrs) - 1, "vol": sd * math.sqrt(252),
                       "sharpe": mu / sd * math.sqrt(252) if sd else None, "max_dd": mdd, "total": ser[-1] - 1}
    metrics = {"computed": computed, "report": metrics}
    rules = [{k: (num(v) if k not in ("策略", "区间") else v) for k, v in r.items()}
             for r in rows(P("backtest", "results", "summary.csv"))]
    rebal = rows(P("reports", "screener_backtest_rebalances.csv"))[-12:]
    return {"curve": curve, "metrics": metrics, "rules": rules, "rebalances": rebal}


def last_closes(tickers):
    """Latest close per ticker (and the SPY series) from the committed price snapshot."""
    want, out, spy = set(tickers) | {"SPY"}, {}, []
    path = P("data", "prices.csv")
    opener = open
    if not os.path.exists(path):
        path, opener = path + ".gz", gzip.open
    try:
        with opener(path, "rt", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                t = r["ticker"]
                if t in want:
                    out[t] = (r["date"][:10], num(r["close"]))
                    if t == "SPY":
                        spy.append((r["date"][:10], num(r["close"])))
    except Exception:
        pass
    return out, spy


def paper():
    acct = jload(P("state", "paper_account.json"), {}) or {}
    hist = {}
    for h in acct.get("history", []):
        hist[h["date"]] = h  # same-day reruns: keep the last
    hist = [hist[d] for d in sorted(hist)]
    pos = acct.get("positions", {})
    closes, spy = last_closes(list(pos))
    equity = hist[-1]["equity"] if hist else acct.get("cash")
    positions = []
    for t, q in sorted(pos.items()):
        d, px = closes.get(t, (None, None))
        mv = q * px if px else None
        positions.append({"ticker": t, "qty": q, "price": px, "price_date": d, "value": mv,
                          "weight": (mv / equity) if (mv and equity) else None})
    # SPY over the same dates, rebased to the paper account's start
    bench = []
    if hist and spy:
        sp = dict(spy)
        base = None
        for h in hist:
            px = sp.get(h["date"])
            if px:
                base = base or px
                bench.append([h["date"], round(hist[0]["equity"] * px / base, 2)])
    tg = sorted(glob.glob(P("state", "targets_*.json")))
    targets = jload(tg[-1]) if tg else None
    peak = acct.get("peak") or equity
    blotter = rows(P("state", "blotter.csv"))[-15:]
    return {"cash": acct.get("cash"), "equity": equity, "peak": peak,
            "drawdown": (equity / peak - 1) if (equity and peak) else None,
            "history": [[h["date"], h["equity"]] for h in hist], "benchmark": bench,
            "positions": positions, "pending": jload(P("state", "pending_orders.json"), []),
            "blotter": blotter, "targets": targets,
            "kill_switch": (jload(P("config", "settings.json"), {}) or {}).get("trader", {}).get("kill_switch_drawdown")}


def factors():
    lib = jload(P("state", "factor_library.json"), {}) or {}
    out = []
    for f in lib.get("factors", []):
        tr, va = f.get("train", {}), f.get("validate", {})
        out.append({"name": f["name"], "family": f.get("family"), "status": f.get("status"),
                    "hypothesis": f.get("hypothesis"), "source": f.get("source"),
                    "train_ic": tr.get("ic_mean"), "train_t": tr.get("ic_t"), "train_hit": tr.get("hit_ratio"),
                    "val_ic": va.get("ic_mean"), "val_t": va.get("ic_t"), "val_hit": va.get("hit_ratio"),
                    "turnover": tr.get("turnover")})
    log = rows(P("state", "miner_log.csv"))
    return {"generated": lib.get("generated"), "train": lib.get("train"), "validate": lib.get("validate"),
            "library": out, "tested": len(log),
            "rejected": sum(1 for r in log if r.get("verdict", "").startswith("reject"))}


def briefs(limit=20):
    out = []
    for f in sorted(glob.glob(P("reports", "briefs", "*.md")), reverse=True)[:limit]:
        name = os.path.basename(f)[:-3]
        with open(f, encoding="utf-8") as fh:
            out.append({"id": name, "text": fh.read()})
    return out


def main():
    data = {
        "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backtest": backtest(), "paper": paper(), "factors": factors(),
        "market": jload(P("reports", "market", "snapshot.json")),
        "briefs": briefs(),
        # filled by the small-account thread when its plan lands (state/small_account.json)
        "small_account": jload(P("state", "small_account.json")),
    }
    with open(P("dashboard", "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"), default=str)
    print("dashboard/data.json", os.path.getsize(P("dashboard", "data.json")), "bytes")


if __name__ == "__main__":
    main()
