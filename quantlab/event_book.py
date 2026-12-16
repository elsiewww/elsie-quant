"""Daily event scanner + the event paper book ($5,000, paper only, never a broker).

Every US trading day after the close (workflow events.yml):
  1. scan today's attention events (big gap / big move on heavy volume, market and cross-asset
     shocks, FOMC / CPI days) with the same definitions as quantlab/events.py
  2. attach headlines for each stock event (what the news was): news archive first
     (quantlab/news.py, data/news/), live Yahoo RSS as fallback
  3. append them to state/events/live_log.csv and fill in the 1/5/20-day forward excess return
     of older rows, so every pattern is also tracked out of sample, live
  4. run the event book: only rules with status "validated" in state/events/rules.json trade.
     Signal at the close, fill next open (5 bp slippage + 1 bp commission), exit at the close
     after `hold` sessions. Max 5 slots x 20%; idle cash sits in BIL.
  5. write reports/events/latest.md; reports/events/YYYY-MM-DD.md only when there is something
     actionable (a new trade, an exit, or a passing rule firing).

usage: python -m quantlab.event_book [--prices data/prices.csv] [--no-news] [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from .data import ROOT, load_panel, membership
from .events import features, load_earnings, market_rules, stock_masks

OUT = os.path.join(ROOT, "state", "events")
REP = os.path.join(ROOT, "reports", "events")
BOOK = os.path.join(OUT, "book.json")
LOG = os.path.join(OUT, "live_log.csv")
START_CASH = 5000.0
SLOTS = 5
SLIP, COMM = 0.0005, 0.0001
LIVE_FROM = "2026-12-16"


def headlines(ticker: str, n: int = 3) -> list[str]:
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (quant research bot)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            root = ET.fromstring(r.read())
        return [re.sub(r"\s+", " ", (i.findtext("title") or "")).strip() for i in root.iter("item")][:n]
    except Exception:  # noqa: BLE001
        return []


def scan(p, day) -> list[dict]:
    f = features(p)
    member = membership(p).reindex(columns=f["gap"].columns, fill_value=False)
    earn = load_earnings(p)
    masks = stock_masks(f, member, earn)
    ev = []
    for name, m in masks.items():
        if day not in m.index or name.startswith("pre_earn"):
            continue
        row = m.loc[day]
        for t in row.index[row.values]:
            ev.append({"date": str(day.date()), "kind": "stock", "rule": name, "ticker": t,
                       "gap": round(float(f["gap"].at[day, t]), 4), "ret": round(float(f["ret"].at[day, t]), 4),
                       "vol_x": round(float(f["vrat"].at[day, t]), 1)})
    for name, (sig, side) in market_rules(p, None).items():
        s = sig.reindex(p.close.index).fillna(False)
        if day in s.index and bool(s.loc[day]):
            ev.append({"date": str(day.date()), "kind": "market", "rule": name, "ticker": "SPY",
                       "ret": round(float(p.close["SPY"].pct_change().loc[day]), 4)})
    # one row per ticker per rule family is enough; keep the most specific stock rule
    return ev


def update_log(p, new: list[dict]):
    cols = ["date", "kind", "rule", "ticker", "gap", "ret", "vol_x", "news", "x1", "x5", "x20"]
    log = pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame(columns=cols)
    if new:
        nd = pd.DataFrame(new)
        nd = nd[~nd.set_index(["date", "rule", "ticker"]).index.isin(
            log.set_index(["date", "rule", "ticker"]).index)] if len(log) else nd
        log = pd.concat([log, nd], ignore_index=True)
    idx = p.close.index
    spy_o, spy_c = p.open["SPY"], p.close["SPY"]
    for i, r in log.iterrows():
        d = pd.Timestamp(r["date"])
        if d not in idx or r["ticker"] not in p.close:
            continue
        k = idx.get_loc(d)
        for h in (1, 5, 20):
            col = f"x{h}"
            if pd.notna(r.get(col)) or k + h >= len(idx):
                continue
            o = p.open[r["ticker"]].iloc[k + 1]
            c = p.close[r["ticker"]].iloc[k + h]
            sr = spy_c.iloc[k + h] / spy_o.iloc[k + 1] - 1
            log.at[i, col] = round(float(c / o - 1 - (0 if r["ticker"] == "SPY" else sr)), 4)
    log[cols].to_csv(LOG, index=False)
    return log


def load_book() -> dict:
    if os.path.exists(BOOK):
        with open(BOOK) as fh:
            return json.load(fh)
    return {"cash": START_CASH, "positions": [], "queue": [], "trades": [], "history": [],
            "start": START_CASH, "live_from": LIVE_FROM}


def run_book(p, day, events: list[dict], rules: list[dict]) -> tuple[dict, list[str]]:
    b = load_book()
    notes = []
    ds = str(day.date())
    if b["history"] and b["history"][-1]["date"] >= ds:
        return b, ["already ran " + ds]
    px = lambda t, col: float(getattr(p, col)[t].loc[day])  # noqa: E731
    # 1) fill queued entries at today's open
    for q in b["queue"]:
        t = q["ticker"]
        if t not in p.close or pd.isna(p.open[t].loc[day]):
            continue
        side = q["side"]
        fill = px(t, "open") * (1 + SLIP * side)
        val = q["value"]
        sh = val / fill
        b["cash"] -= side * sh * fill + COMM * val
        b["positions"].append({"ticker": t, "side": side, "shares": sh, "entry": fill, "entry_date": ds,
                               "hold": q["hold"], "rule": q["rule"], "days": 0})
        notes.append(f"开仓 {'买入' if side > 0 else '卖空'} {t} @ {fill:.2f}（{q['rule']}，持有 {q['hold']} 天）")
    b["queue"] = []
    # 2) age positions, exit at today's close when due
    keep = []
    for pos in b["positions"]:
        pos["days"] += 1
        if pos["days"] >= pos["hold"]:
            t = pos["ticker"]
            fill = px(t, "close") * (1 - SLIP * pos["side"])
            b["cash"] += pos["side"] * pos["shares"] * fill - COMM * pos["shares"] * fill
            pnl = pos["side"] * pos["shares"] * (fill - pos["entry"])
            b["trades"].append({**{k: pos[k] for k in ("ticker", "side", "entry_date", "entry", "rule")},
                                "exit_date": ds, "exit": fill, "pnl": round(pnl, 2),
                                "live": ds >= b["live_from"]})
            notes.append(f"平仓 {t} @ {fill:.2f}，盈亏 ${pnl:,.2f}")
        else:
            keep.append(pos)
    b["positions"] = keep
    # 3) mark to market
    eq = b["cash"] + sum(p_["side"] * p_["shares"] * px(p_["ticker"], "close") for p_ in b["positions"])
    # 4) new signals from validated rules -> queue for tomorrow's open
    ok = {(r["rule"], r["side"]): r for r in rules if r.get("status") == "validated"}
    free = SLOTS - len(b["positions"])
    held = {p_["ticker"] for p_ in b["positions"]}
    for e in sorted(events, key=lambda e: -abs(e.get("gap") or e.get("ret") or 0)):
        if free <= 0:
            break
        for side_name, side in (("long", 1), ("short", -1), ("follow", 0)):
            key = (e["rule"] if e["kind"] == "stock" else f"{e['rule']}:{e.get('trade', 'SPY')}", side_name)
            r = ok.get(key)
            if not r:
                continue
            s = side if side else (1 if (e.get("ret") or 0) > 0 else -1)
            t = e["ticker"]
            if t in held:
                continue
            b["queue"].append({"ticker": t, "side": s, "value": round(eq / SLOTS, 2), "hold": int(r["hold"]),
                               "rule": e["rule"], "signal_date": ds})
            held.add(t); free -= 1
            notes.append(f"信号 {t}：{e['rule']} → 明天开盘{'买入' if s > 0 else '卖空'}")
    b["history"].append({"date": ds, "equity": round(eq, 2), "cash": round(b["cash"], 2),
                         "n_pos": len(b["positions"])})
    with open(BOOK, "w") as fh:
        json.dump(b, fh, indent=1)
    return b, notes


def market_rule_events(events):
    out = []
    for e in events:
        if e["kind"] == "market":
            for tick in ("SPY", "QQQ", "SMH"):
                out.append({**e, "ticker": tick, "trade": tick})
        else:
            out.append(e)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prices", default=None)
    ap.add_argument("--no-news", action="store_true")
    ap.add_argument("--date", default=None)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True); os.makedirs(REP, exist_ok=True)
    p = load_panel(a.prices)
    day = pd.Timestamp(a.date) if a.date else p.close["SPY"].dropna().index[-1]
    events = scan(p, day)
    seen = set()
    for e in events:
        if e["kind"] == "stock" and e["ticker"] not in seen and not a.no_news:
            seen.add(e["ticker"])
            arch = []
            try:
                from .news import recent_for
                arch = recent_for(e["ticker"], str(day.date()))
            except Exception:  # noqa: BLE001
                pass
            e["news"] = " | ".join(arch or headlines(e["ticker"]))
    news = {e["ticker"]: e.get("news", "") for e in events if e.get("news")}
    for e in events:
        if e["kind"] == "stock" and not e.get("news"):
            e["news"] = news.get(e["ticker"], "")
    log = update_log(p, events)
    rules_path = os.path.join(OUT, "rules.json")
    rules = json.load(open(rules_path)) if os.path.exists(rules_path) else []
    b, notes = run_book(p, day, market_rule_events(events), rules)
    write_reports(day, events, log, b, notes, rules)
    print("\n".join(notes) or "no trades")


def write_reports(day, events, log, b, notes, rules):
    ds = str(day.date())
    val = [r for r in rules if r.get("status") == "validated"]
    prob = [r for r in rules if r.get("status") == "probation"]
    eq = b["history"][-1]["equity"] if b["history"] else START_CASH
    lines = [f"# 事件扫描 {ds}", "", "模拟研究，不是投资建议。", "",
             f"事件账户净值 ${eq:,.2f}（起始 ${START_CASH:,.0f}），持仓 {len(b['positions'])}，"
             f"排队 {len(b['queue'])}。可交易规则：已验证 {len(val)} 条，观察 {len(prob)} 条。", ""]
    if notes:
        lines += ["## 今天的操作", ""] + [f"- {n}" for n in notes] + [""]
    stock = [e for e in events if e["kind"] == "stock"]
    mk = [e for e in events if e["kind"] == "market"]
    if mk:
        lines += ["## 大盘 / 跨资产事件", ""] + [f"- {e['rule']}（SPY {e['ret']:+.2%}）" for e in mk] + [""]
    if stock:
        df = pd.DataFrame(stock).sort_values("gap", key=abs, ascending=False).drop_duplicates("ticker")
        lines += ["## 有新闻、价格真的动了的股票", "", "| 股票 | 类型 | 跳空 | 当日 | 量比 | 新闻 |", "|---|---|---|---|---|---|"]
        for _, e in df.head(25).iterrows():
            lines.append(f"| {e['ticker']} | {e['rule']} | {e['gap']:+.1%} | {e['ret']:+.1%} | {e['vol_x']} | "
                         f"{str(e.get('news') or '')[:160].replace('|', '/')} |")
        lines.append("")
    done = log.dropna(subset=["x5"]) if len(log) else log
    if len(done):
        g = done.groupby("rule")["x5"].agg(["count", "mean"]).sort_values("count", ascending=False)
        lines += ["## 实跑追踪：事件后 5 天相对 SPY", "", g.round(4).to_markdown(), ""]
    txt = "\n".join(lines)
    with open(os.path.join(REP, "latest.md"), "w") as fh:
        fh.write(txt)
    if notes and any(not n.startswith("already") for n in notes):
        with open(os.path.join(REP, f"{ds}.md"), "w") as fh:
            fh.write(txt)


if __name__ == "__main__":
    main()
