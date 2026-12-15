"""Global market snapshot for the daily briefs (runs on GitHub Actions; Yahoo is reachable there).

Writes reports/market/snapshot.json (latest) and reports/market/snapshot_<UTC stamp>.json.
Each quote: last price, previous close, change %, 5-day change %, time of the last price.
US names use 5-minute bars with pre/post market included, so before 9:30 ET the
"last" is the pre-market price and after 16:00 ET it is the after-hours price.

usage: python -m quantlab.market_snapshot
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

from .data import ROOT

# (ticker, label, group). Groups decide where the dashboard and the brief show them.
WATCH = [
    # Asia
    ("^N225", "日经225", "asia"), ("1306.T", "东证指数 ETF", "asia"), ("^HSI", "恒生指数", "asia"),
    ("HSTECH.HK", "恒生科技", "asia"), ("000001.SS", "上证指数", "asia"), ("399006.SZ", "创业板指", "asia"),
    ("000688.SS", "科创50", "asia"), ("^KS11", "韩国 KOSPI", "asia"), ("^TWII", "台湾加权", "asia"),
    # Europe
    ("^FTSE", "伦敦 FTSE 100", "europe"), ("^GDAXI", "德国 DAX", "europe"), ("^STOXX50E", "欧洲斯托克50", "europe"),
    # FX / rates / carry
    ("JPY=X", "美元/日元", "fx"), ("CNY=X", "美元/人民币", "fx"), ("EURJPY=X", "欧元/日元", "fx"),
    ("DX-Y.NYB", "美元指数", "fx"), ("^TNX", "美债10年收益率", "fx"), ("^IRX", "美债3月收益率", "fx"),
    # US futures, vol, commodities, crypto
    ("ES=F", "标普500期货", "futures"), ("NQ=F", "纳指100期货", "futures"), ("RTY=F", "罗素2000期货", "futures"),
    ("YM=F", "道指期货", "futures"), ("^VIX", "VIX", "futures"), ("CL=F", "原油", "futures"),
    ("GC=F", "黄金", "futures"), ("BTC-USD", "比特币", "futures"),
    # AI chain outside the US
    ("2330.TW", "台积电", "ai_asia"), ("8035.T", "东京电子", "ai_asia"), ("6857.T", "爱德万测试", "ai_asia"),
    ("9984.T", "软银集团", "ai_asia"), ("6920.T", "Lasertec", "ai_asia"), ("000660.KS", "SK 海力士", "ai_asia"),
    ("005930.KS", "三星电子", "ai_asia"), ("9988.HK", "阿里巴巴", "ai_asia"), ("0700.HK", "腾讯", "ai_asia"),
    ("9888.HK", "百度", "ai_asia"), ("0981.HK", "中芯国际", "ai_asia"), ("1810.HK", "小米", "ai_asia"),
    ("688256.SS", "寒武纪", "ai_asia"), ("ASML.AS", "ASML", "ai_europe"), ("SAP.DE", "SAP", "ai_europe"),
    ("ARM", "ARM", "ai_europe"),
    # US (pre/post market aware)
    ("SPY", "SPY", "us"), ("QQQ", "QQQ", "us"), ("IWM", "IWM", "us"), ("SMH", "半导体 SMH", "us"),
    ("NVDA", "英伟达", "us_ai"), ("AVGO", "博通", "us_ai"), ("META", "Meta", "us_ai"), ("ORCL", "甲骨文", "us_ai"),
    ("MSFT", "微软", "us_ai"), ("GOOGL", "谷歌", "us_ai"), ("AMZN", "亚马逊", "us_ai"), ("AMD", "AMD", "us_ai"),
    ("TSM", "台积电 ADR", "us_ai"), ("MU", "美光", "us_ai"), ("PLTR", "Palantir", "us_ai"), ("TSLA", "特斯拉", "us_ai"),
]
US_GROUPS = {"us", "us_ai"}


TZ = [(("^N225", ".T"), "Asia/Tokyo"), (("^HSI", ".HK"), "Asia/Hong_Kong"),
      ((".SS", ".SZ"), "Asia/Shanghai"), (("^KS11", ".KS"), "Asia/Seoul"), (("^TWII", ".TW"), "Asia/Taipei"),
      (("^FTSE",), "Europe/London"), (("^GDAXI", "^STOXX50E", ".DE", ".AS"), "Europe/Berlin")]


def _tz(t):
    """Exchange time zone, so a bar is counted on its own session date (a batch download puts
    every ticker on one shared index, where Tokyo's morning shows up as the previous US evening)."""
    for keys, tz in TZ:
        if any(t == k or t.endswith(k) for k in keys):
            return tz
    return "America/New_York"


def _pct(a, b):
    try:
        return round((float(a) / float(b) - 1) * 100, 2)
    except Exception:
        return None


def _daily(tickers):
    for attempt in range(3):
        try:
            return yf.download(tickers, period="15d", interval="1d", group_by="ticker",
                               auto_adjust=False, progress=False, threads=True)
        except Exception as e:  # network hiccup
            print("retry daily", e); time.sleep(5 * (attempt + 1))
    return pd.DataFrame()


def _intraday(tickers, prepost):
    for attempt in range(3):
        try:
            return yf.download(tickers, period="5d", interval="15m", prepost=prepost, group_by="ticker",
                               auto_adjust=False, progress=False, threads=True)
        except Exception as e:
            print("retry intraday", e); time.sleep(5 * (attempt + 1))
    return pd.DataFrame()


def _col(df, t):
    if df is None or df.empty or t not in df.columns.get_level_values(0):
        return None
    s = df[t]["Close"].dropna()
    return s if len(s) else None


def snapshot():
    """Daily bars give the 5-day change; 15-minute bars give the latest print, because Yahoo's
    daily bar for some Asian indices lags a day. US names include pre/post-market prints."""
    tickers = [t for t, _, _ in WATCH]
    daily = _daily(tickers)
    us = [t for t, _, g in WATCH if g in US_GROUPS]
    intra_us = _intraday(us, True)
    intra_rest = _intraday([t for t in tickers if t not in us], False)
    out = []
    for t, label, group in WATCH:
        row = {"ticker": t, "label": label, "group": group}
        d = _col(daily, t)
        i = _col(intra_us if t in us else intra_rest, t)
        if d is None and i is None:
            row["error"] = "no data"; out.append(row); continue
        if d is not None:
            d.index = pd.to_datetime(d.index).tz_localize(None)
        last = prev = five = None
        last_t, session = None, "regular"
        if i is not None:
            idx = i.index if i.index.tz is not None else i.index.tz_localize("UTC")
            i = pd.Series(i.values, index=idx.tz_convert(_tz(t)))
            local = i.index  # exchange-local timestamps
            days = sorted(set(local.date))
            today = days[-1]
            last, last_t = float(i.iloc[-1]), local[-1]
            if t in us:
                ny = last_t.tz_convert("America/New_York") if last_t.tzinfo else last_t
                mins = ny.hour * 60 + ny.minute
                session = "pre" if mins < 570 else ("post" if mins >= 960 else "regular")
            elif d is not None and d.index[-1].date() >= today:
                # the daily bar for the same session exists: its close is the official one
                # (15-minute bars can miss the closing auction)
                last = float(d.iloc[-1])
            # previous session close: the later of the daily bars before today and the intraday
            # bars of the previous session (Yahoo's daily bar for some Asian indices lags a day;
            # on the same date the daily close wins because it includes the closing auction)
            dprev = dprev_date = None
            if d is not None:
                before = d[d.index.date < today]
                if len(before):
                    dprev, dprev_date = float(before.iloc[-1]), before.index[-1].date()
            prev = dprev
            if t not in us and len(days) > 1 and (dprev_date is None or days[-2] > dprev_date):
                prev = float(i[local.date == days[-2]].iloc[-1])
        if last is None and d is not None:
            last, last_t = float(d.iloc[-1]), d.index[-1]
        if prev is None and d is not None and len(d) > 1:
            prev = float(d.iloc[-2]) if d.index[-1].date() >= getattr(last_t, "date", lambda: last_t)() else float(d.iloc[-1])
        if d is not None and len(d) > 5:
            five = float(d.iloc[-6])
        if hasattr(last_t, "tzinfo") and last_t.tzinfo is not None:
            last_t = last_t.tz_convert("America/New_York")
        row.update({
            "last": round(last, 4), "prev_close": round(prev, 4) if prev else None,
            "chg_pct": _pct(last, prev) if prev else None, "chg5_pct": _pct(last, five) if five else None,
            "as_of": str(last_t), "session": session,
            "spark": [round(float(x), 4) for x in d.tail(10).tolist()] if d is not None else [],
        })
        out.append(row)
    by = {r["ticker"]: r for r in out}
    jpy = by.get("JPY=X", {})
    # Yen carry gauge: a fast yen rally (USD/JPY falling) has preceded carry unwinds (e.g. Aug 2024).
    carry = {"usdjpy": jpy.get("last"), "chg_pct": jpy.get("chg_pct"), "chg5_pct": jpy.get("chg5_pct"), "flag": "calm"}
    c1, c5 = jpy.get("chg_pct") or 0, jpy.get("chg5_pct") or 0
    if c1 <= -1.0 or c5 <= -2.5:
        carry["flag"] = "yen_surge"   # carry-unwind risk for US high-beta / AI names
    elif c1 <= -0.5 or c5 <= -1.2:
        carry["flag"] = "yen_firming"
    vix = by.get("^VIX", {}).get("last")
    return {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "quotes": out, "carry": carry, "vix": vix,
            "missing": [r["ticker"] for r in out if r.get("error")]}


def main():
    snap = snapshot()
    d = os.path.join(ROOT, "reports", "market")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "snapshot.json"), "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    stamp = snap["generated_utc"].replace(":", "").replace("-", "")[:13]
    with open(os.path.join(d, f"snapshot_{stamp}.json"), "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False)
    # keep two weeks of dated snapshots
    cutoff = time.time() - 14 * 86400
    for f in os.listdir(d):
        if f.startswith("snapshot_") and os.path.getmtime(os.path.join(d, f)) < cutoff:
            os.remove(os.path.join(d, f))
    print(f"{len(snap['quotes'])} quotes, missing={snap['missing']}, carry={snap['carry']}")


if __name__ == "__main__":
    main()
