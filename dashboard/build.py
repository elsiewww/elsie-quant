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


def spy_now():
    """SPY closes from the daily ETF snapshot, adjusted as of today. Books store the SPY close they saw each day,
    and later dividends rewrite the adjusted history, so comparing against the stored values drifts (BACKLOG 12-29)."""
    out = {}
    try:
        with gzip.open(P("data", "etf_prices.csv.gz"), "rt", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["ticker"] == "SPY" and r["close"]:
                    out[r["date"][:10]] = num(r["close"])
    except Exception:
        pass
    return out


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


def _mdd(vals):
    peak, mdd = 0, 0
    for v in vals:
        peak = max(peak, v); mdd = min(mdd, v / peak - 1)
    return mdd


def trade_stats(trades):
    """Win rate and payoff on closed trades (pnl recorded at the exit), replay and live together."""
    pn = [t["pnl"] for t in trades if t.get("pnl") is not None]
    if not pn:
        return None
    w = [x for x in pn if x > 0]
    l = [x for x in pn if x <= 0]
    aw = sum(w) / len(w) if w else 0.0
    al = sum(l) / len(l) if l else 0.0
    return {"n": len(pn), "win": len(w) / len(pn), "avg_win": aw, "avg_loss": al,
            "payoff": aw / abs(al) if al else None, "total": sum(pn),
            "since": min(t["date"] for t in trades if t.get("pnl") is not None)}


def books(factor_book):
    """Paper trader books (state/books/*.json) in one shape, plus the factor book."""
    out = []
    files = sorted(glob.glob(P("state", "books", "*.json")))
    raw = [jload(f) for f in files if os.path.basename(f) != "summary.json"]
    raw = [b for b in raw if b and "key" in b]
    tick = {t for b in raw if b for t in b.get("pos", {})}
    closes, _ = last_closes(tick)
    spyd_now = spy_now()
    order = {"aggr": 0, "aggr_vt": 1, "trader": 2, "small": 3, "trend": 4, "lowvol": 5, "vix_switch": 6, "vix_switch_late": 7}
    for b in sorted((b for b in raw if b), key=lambda b: order.get(b["key"], 9)):
        h = b["hist"]
        eq = h[-1]["equity"] if h else b["start_cash"]
        pos = []
        for t, v in b["pos"].items():
            d, px = closes.get(t, (None, None))
            q = v["qty"]
            pos.append({"ticker": t, "qty": q, "avg": v["avg"], "price": px, "value": q * px if px else None,
                        "upnl": q * (px - v["avg"]) if px else None, "stop": v.get("stop"), "target": v.get("target"),
                        "opened": v.get("opened")})
        opt = b.get("opt")
        if opt:
            opt = {**opt, "liability": opt["value"] * 100 * opt["n"], "upnl": (opt["credit"] - opt["value"]) * 100 * opt["n"]}
        vals = [x["equity"] for x in h]
        out.append({"key": b["key"], "name": b["name"], "desc": b["desc"], "start": b["start_cash"], "equity": eq,
                    "ret": eq / b["start_cash"] - 1, "day_pnl": (h[-1]["equity"] - h[-2]["equity"]) if len(h) > 1 else 0,
                    "max_dd": _mdd(vals), "cash": b["cash"], "asof": b.get("last"),
                    "hist": [[x["date"], x["equity"]] for x in h], "spy": [[x["date"], spyd_now.get(x["date"], x["spy"])] for x in h],
                    "positions": pos, "option": opt, "orders": b["orders"], "trades": b["trades"][-60:],
                    "n_trades": len(b["trades"]), "stats": trade_stats(b["trades"]),
                    "live_from": b.get("live_from", "2026-12-15")})
    # the event-driven account (another thread; state/events/book.json), shown once it exists
    ev = jload(P("state", "events", "book.json"))
    if ev and ev.get("history"):
        h = [[x["date"], x["equity"]] if isinstance(x, dict) else list(x[:2]) for x in ev["history"]]
        start = ev.get("start_cash") or ev.get("start") or h[0][1]
        evpos = ev.get("positions") or ev.get("pos") or {}
        if isinstance(evpos, list):  # event_book.py keeps a list of {ticker, side, shares, entry, entry_date}
            evpos = {x["ticker"]: {"qty": x.get("side", 1) * x.get("shares", 0), "avg": x.get("entry"),
                                   "opened": x.get("entry_date")} for x in evpos}
        ecl, _ = last_closes(set(evpos))
        pos = []
        for t, v in evpos.items():
            q = v.get("qty") if isinstance(v, dict) else v
            px = ecl.get(t, (None, None))[1]
            pos.append({"ticker": t, "qty": q, "avg": v.get("avg") if isinstance(v, dict) else None, "price": px,
                        "value": q * px if px and q is not None else None,
                        "upnl": q * (px - v["avg"]) if px and q is not None and isinstance(v, dict) and v.get("avg") else None,
                        "stop": None,
                        "target": None, "opened": v.get("opened") if isinstance(v, dict) else None})
        spyd = dict(next((b["spy"] for b in out if b.get("spy")), []))
        out.append({"key": "events", "name": ev.get("name", "事件驱动（$5,000）"),
                    "desc": ev.get("desc", "新闻和事件驱动的交易，由“发现新闻驱动的交易机会”线程维护。报告：reports/events/latest.md"),
                    "start": start, "equity": h[-1][1], "ret": h[-1][1] / start - 1,
                    "day_pnl": (h[-1][1] - h[-2][1]) if len(h) > 1 else 0, "max_dd": _mdd([x[1] for x in h]),
                    "cash": ev.get("cash"), "asof": h[-1][0], "hist": h,
                    "spy": [[d, spyd[d]] for d, _ in h if d in spyd], "positions": pos, "option": None,
                    "orders": [], "trades": (ev.get("trades") or [])[-60:], "n_trades": len(ev.get("trades") or []),
                    "live_from": ev.get("live_from", h[0][0])})
    # the screener/factor account (quantlab/trader.py) in the same shape
    fb = factor_book
    if fb and fb.get("history"):
        h = fb["history"]
        start = h[0][1]
        bl = rows(P("state", "blotter.csv"))
        trades = [{"date": r.get("fill_date") or r.get("created"), "ticker": r["ticker"], "side": r["side"],
                   "qty": num(r["qty"]), "px": num(r.get("fill_px")), "tag": "factor", "pnl": None,
                   "note": r["status"], "live": True} for r in bl if r.get("status") == "FILLED"]
        out.append({"key": "factor", "name": "因子组合：SPY 状态仓位 + 因子 + BIL", "start": start,
                    "desc": "screener 每月第一个交易日按市场状态和因子库定目标仓位（现在熊市·波动：SPY 21%，BIL 79%），"
                            "过合规检查后次日开盘成交；回撤 15% 熔断。2026-12-14 开始。",
                    "equity": fb["equity"], "ret": fb["equity"] / start - 1,
                    "day_pnl": (h[-1][1] - h[-2][1]) if len(h) > 1 else 0, "max_dd": _mdd([x[1] for x in h]),
                    "cash": fb["cash"], "asof": h[-1][0], "hist": h,
                    "spy": [], "positions": [{"ticker": p["ticker"], "qty": p["qty"], "avg": None, "price": p["price"],
                                              "value": p["value"], "upnl": None, "stop": None, "target": None,
                                              "opened": None} for p in fb["positions"]],
                    "option": None, "orders": [{"ticker": o["ticker"], "dq": o["qty"] if o["side"] == "BUY" else -o["qty"],
                                                "tag": "factor", "note": f"限价 {o['limit']}"} for o in fb["pending"]],
                    "trades": trades[-60:], "n_trades": len(trades), "live_from": "2026-12-14"})
    return out


def plan(bks):
    """Progress against docs/milestones.json (the PRD's measurable milestones)."""
    ms = jload(P("docs", "milestones.json")) or {}
    lf = ms.get("live_from", "2026-12-15")
    reg_rows = []
    if os.path.exists(P("state", "mining", "registry.csv")):
        with open(P("state", "mining", "registry.csv"), encoding="utf-8") as fh:
            reg_rows = list(csv.DictReader(fh))
    daily = jload(P("state", "mining", "daily.json")) or []
    acc = jload(P("state", "mining", "accepted.json")) or []
    lib = jload(P("state", "factor_library.json")) or {"factors": []}
    spy = {}
    for b in bks:
        spy.update(dict(b.get("spy") or []))
    live, limits = [], ms.get("limits", {})
    for b in bks:
        h = b["hist"]
        blf = b.get("live_from") or lf
        base = [x for x in h if x[0] < blf] or h[:1]
        lv = [x for x in h if x[0] >= blf]
        if not base or not lv:
            continue
        b0, d0 = base[-1][1], base[-1][0]
        pk, dd = b0, 0.0
        for _, e in lv:
            pk = max(pk, e); dd = max(dd, 1 - e / pk)
        s0, s1 = spy.get(d0), spy.get(lv[-1][0])
        spk, sdd = s0 or 0, 0.0
        for d, _ in lv:
            if spy.get(d):
                spk = max(spk, spy[d]); sdd = max(sdd, 1 - spy[d] / spk)
        ret, sret = lv[-1][1] / b0 - 1, (s1 / s0 - 1) if s0 and s1 else None
        live.append({"key": b["key"], "name": b["name"], "days": len(lv), "ret": ret, "spy": sret,
                     "dd": dd, "spy_dd": sdd, "max_dd": abs(b.get("max_dd") or 0),
                     "limit": limits.get(b["key"]), "trades": sum(1 for t in b["trades"] if t["date"] >= blf)})
    latest = max((b.get("asof") or "" for b in bks), default="")
    sc = jload(P("state", "selfcheck.json")) or {"issues": []}
    bugs_open = 0
    if os.path.exists(P("docs", "BUGS.md")):
        bugs_open = sum(1 for ln in open(P("docs", "BUGS.md"), encoding="utf-8") if ln.lstrip().startswith("- [ ]"))
    issues = list(sc.get("issues", []))
    missed = [i for i in issues if "missed live days" in i]
    gl = ms.get("go_live", {})
    for x in live:
        why = []
        if x["days"] < gl.get("min_days", 63): why.append(f"实跑 {x['days']}/{gl.get('min_days', 63)} 天")
        if x["spy"] is None or x["ret"] < x["spy"]: why.append("收益没跑赢 SPY")
        if x["limit"] is not None and x["dd"] > x["limit"]: why.append("回撤超过上限")
        if x["key"] not in gl.get("backtest_ok", []): why.append("回测验证期没跑赢 SPY")
        if x["trades"] < gl.get("min_trades", 3): why.append(f"实跑成交 {x['trades']}/{gl.get('min_trades', 3)} 笔")
        if any(i.startswith(x["key"] + ":") for i in issues): why.append("自检有问题")
        x["ready"], x["not_ready"] = not why, why
    metrics = {
        "tested_total": len(reg_rows),
        "gen_validated": sum(1 for x in acc if x.get("status") == "validated"),
        "lib_validated": sum(1 for x in lib["factors"] if x.get("status") == "validated"),
        "books_live": sum(1 for x in live if x["days"] > 0),
        "uptodate": int(bool(bks) and all(b.get("asof") == latest for b in bks)),
        "limits_ok": int(all(x["limit"] is None or abs(x["max_dd"]) <= x["limit"] for x in live)),
        "beat_spy": sum(1 for x in live if x["days"] >= 20 and x["spy"] is not None and x["ret"] >= x["spy"] and x["dd"] <= x["spy_dd"]),
        "trader_live_trades": next((x["trades"] for x in live if x["key"] == "trader"), 0),
        "live_days": max((x["days"] for x in live), default=0),
        "monthly_reviews": len(glob.glob(P("reports", "reviews", "*-monthly.md"))),
        "ready_books": sum(1 for x in live if x.get("ready")),
        "open_issues": len(issues) + bugs_open,
        "no_open_issues": int(len(issues) + bugs_open == 0),
        "no_missed_days": int(not missed),
    }
    mls = []
    for m in ms.get("milestones", []):
        checks = [{**c, "value": metrics.get(c["metric"], 0), "ok": metrics.get(c["metric"], 0) >= c["target"]}
                  for c in m["checks"]]
        mls.append({**m, "checks": checks, "done": all(c["ok"] for c in checks)})
    reviews = sorted(os.path.basename(f)[:-3] for f in glob.glob(P("reports", "reviews", "*.md")))
    return {"live_from": lf, "metrics": metrics, "selfcheck": {"asof": sc.get("asof"), "issues": issues, "bugs_open": bugs_open, "feed_behind": len(sc.get("feed_behind", []))}, "milestones": mls, "live": live,
            "mining": daily[-15:], "daily_target": ms.get("daily", {}), "weekly_target": ms.get("weekly", {}),
            "reviews": reviews[-6:], "latest_accepted": acc[-5:] and [
                {"name": x["name"], "status": x["status"], "t": x["train"].get("ic_t"), "hyp": x["hypothesis"]} for x in acc[-5:]]}


def main():
    data = {
        "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backtest": backtest(), "paper": paper(), "factors": factors(),
        "market": jload(P("reports", "market", "snapshot.json")),
        "briefs": briefs(),
        # backtest/ranking/ranking.py: every strategy by month and year vs SPY (Elsie 12-16)
        "ranking": jload(P("backtest", "ranking", "ranking.json")),
        # filled by the small-account thread when its plan lands (state/small_account.json)
        "small_account": jload(P("state", "small_account.json")),
    }
    data["books"] = books(data["paper"])
    fb = next((b for b in data["books"] if b["key"] == "factor"), None)
    if fb and not fb.get("spy"):
        ref = next((b for b in data["books"] if b.get("spy")), None)
        if ref:
            fb["spy"] = ref["spy"]
    data["plan"] = plan(data["books"])
    with open(P("dashboard", "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"), default=str)
    print("dashboard/data.json", os.path.getsize(P("dashboard", "data.json")), "bytes")


if __name__ == "__main__":
    main()
