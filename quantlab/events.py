"""Event-driven research: does the price actually move on news, and does the move continue?

Events are detected from what the market did, not from headlines, so every one is
tradable at the close it shows up on (signal at the close, fill at the next open,
like the paper books):

  stock "attention" days   overnight gap >= K x the stock's own 20-day daily vol AND
                           volume >= V x its 20-day average (earnings, guidance, deals,
                           downgrades; when data/earnings_dates.csv.gz exists each
                           event is tagged earnings / not earnings from SEC 8-K item 2.02)
  market shock days        SPY return beyond +-2.5 x its 60-day vol
  macro days               FOMC decision days (data/macro_dates.csv when present)

Each rule is judged on trade-level excess return over SPY for the same holding
window, after 10 bp round trip. Train 2010-2022 decides pass/fail (|t| >= 3 because
many variants are tried); 2023-2026 only says validated / probation, same as the
factor gates in docs/PRD.md.

usage: python -m quantlab.events            # study, writes reports/EVENTS.md + state/events/rules.json
       python -m quantlab.events --today    # today's signals from the passing rules
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import ROOT, load_panel, membership

TRAIN = ("2010-01-01", "2022-12-31")
VALID = ("2023-01-01", "2026-12-31")
COST = 0.0010          # round trip
T_GATE = 3.0
MIN_TRADES = 200       # train
OUT_DIR = os.path.join(ROOT, "state", "events")


@dataclass
class Rule:
    name: str
    side: int            # +1 long, -1 short
    hold: int            # trading days, entry next open, exit close of day `hold`
    desc: str


def features(p) -> dict[str, pd.DataFrame]:
    c, o, h, l, v = p.close, p.open, p.high, p.low, p.volume
    prev = c.shift(1)
    ret = c / prev - 1
    vol20 = ret.rolling(20, min_periods=15).std().shift(1)
    gap = o / prev - 1
    vavg = v.rolling(20, min_periods=15).mean().shift(1)
    rng = (h - l).replace(0, np.nan)
    return {
        "ret": ret, "retz": ret / vol20, "gap": gap, "gapz": gap / vol20, "vrat": v / vavg,
        "cloc": (c - l) / rng,                 # 1 = closed at the high
        "intraday": c / o - 1,
        "ma50": c / c.rolling(50, min_periods=40).mean() - 1,
        "ma200": c / c.rolling(200, min_periods=150).mean() - 1,
        "dv": (c * v).rolling(20, min_periods=15).mean(),
    }


def fwd(p, hold: int) -> pd.DataFrame:
    """Return from next open to close `hold` days later (signal day = row)."""
    entry = p.open.shift(-1)
    exit_ = p.close.shift(-hold)
    return exit_ / entry - 1


def stock_masks(f, member, earn=None) -> dict[str, pd.DataFrame]:
    liq = f["dv"] >= 2e7
    big = (f["vrat"] >= 2.0) & liq
    up = big & (f["gapz"] >= 3)
    dn = big & (f["gapz"] <= -3)
    strong = (f["cloc"] >= 0.7) & (f["intraday"] > 0)
    weak = (f["cloc"] <= 0.3) & (f["intraday"] < 0)
    m = {
        "gapup_strong": up & strong, "gapup_weak": up & weak, "gapup_any": up,
        "gapdn_weak": dn & weak, "gapdn_strong": dn & strong, "gapdn_any": dn,
        "gapup_strong_uptrend": up & strong & (f["ma200"] > 0),
        "gapdn_strong_uptrend": dn & strong & (f["ma200"] > 0),
        "gapup_big": big & (f["gapz"] >= 5) & strong,
        # big down day on heavy volume (news) vs no volume; intraday news = no gap, move in session
        "loud_drop": (f["retz"] <= -3) & (f["vrat"] >= 2) & liq,
        "quiet_drop": (f["retz"] <= -3) & (f["vrat"] < 1.5) & liq,
        "loud_rip": (f["retz"] >= 3) & (f["vrat"] >= 2) & liq,
        "intraday_news_dn": (f["gapz"].abs() < 1) & (f["retz"] <= -3) & (f["vrat"] >= 2) & liq,
        "intraday_news_up": (f["gapz"].abs() < 1) & (f["retz"] >= 3) & (f["vrat"] >= 2) & liq,
        "loud_drop_downtrend": (f["retz"] <= -3) & (f["vrat"] >= 2) & liq & (f["ma200"] < 0),
        "loud_drop_uptrend": (f["retz"] <= -3) & (f["vrat"] >= 2) & liq & (f["ma200"] > 0),
    }
    if earn is not None:
        e = earn.reindex_like(f["gap"]).fillna(False).astype(bool)
        m.update({
            "earn_gapup_strong": up & strong & e, "earn_gapdn_weak": dn & weak & e,
            "earn_gapup_any": up & e, "earn_gapdn_any": dn & e,
            "earn_gapdn_strong": dn & strong & e,
            "nonearn_gapup_strong": up & strong & ~e, "nonearn_gapdn_weak": dn & weak & ~e,
            "nonearn_gapdn_any": dn & ~e, "nonearn_gapup_any": up & ~e,
            # pre-earnings run-up without look-ahead: the NEXT report is expected about one
            # quarter (~63 sessions) after the last one, so enter ~5 sessions before that
            "pre_earn_58": e.shift(58).fillna(False).astype(bool) & liq,
            "pre_earn_55": e.shift(55).fillna(False).astype(bool) & liq,
        })
    return {k: (v & member) for k, v in m.items()}


def load_earnings(p) -> pd.DataFrame | None:
    """8-K item 2.02 acceptance dates -> date x ticker bool of the first session that saw it."""
    path = os.path.join(ROOT, "data", "earnings_dates.csv.gz")
    if not os.path.exists(path):
        return None
    e = pd.read_csv(path)
    ts = pd.to_datetime(e["accepted"])
    # filed after 16:00 ET -> first reaction next session; before the open -> same day
    d = ts.dt.normalize() + pd.to_timedelta((ts.dt.hour >= 16).astype(int), unit="D")
    idx = p.close.index
    pos = idx.searchsorted(d.values)
    ok = pos < len(idx)
    out = pd.DataFrame(False, index=idx, columns=p.close.columns)
    for t, i in zip(e["ticker"][ok], pos[ok]):
        if t in out.columns:
            out.iat[i, out.columns.get_loc(t)] = True
            if i + 1 < len(idx):  # reaction can land the next session if timing is off
                out.iat[i + 1, out.columns.get_loc(t)] = True
    return out


def trades(mask: pd.DataFrame, r: pd.DataFrame, spy_r: pd.Series, side: int) -> pd.DataFrame:
    s = mask.stack()
    s = s[s]
    if s.empty:
        return pd.DataFrame(columns=["date", "ticker", "ret", "excess"])
    df = s.reset_index().iloc[:, :2]
    df.columns = ["date", "ticker"]
    rr = r.stack()
    df["ret"] = rr.reindex(pd.MultiIndex.from_frame(df[["date", "ticker"]])).values
    df["spy"] = spy_r.reindex(df["date"]).values
    df = df.dropna()
    df["excess"] = side * (df["ret"] - df["spy"]) - COST
    df["ret"] = side * df["ret"] - COST
    return df


def summarize(df: pd.DataFrame, lo, hi) -> dict:
    d = df[(df["date"] >= lo) & (df["date"] <= hi)]
    n = len(d)
    if n < 10:
        return {"n": n}
    # cluster by date: many stocks on the same day aren't independent
    by_day = d.groupby("date")["excess"].mean()
    t = by_day.mean() / (by_day.std(ddof=1) / np.sqrt(len(by_day))) if len(by_day) > 2 else np.nan
    return {"n": n, "days": int(len(by_day)), "mean_excess_bp": round(1e4 * d["excess"].mean(), 1),
            "median_excess_bp": round(1e4 * d["excess"].median(), 1),
            "hit": round(float((d["excess"] > 0).mean()), 3), "t_by_day": round(float(t), 2),
            "mean_raw_bp": round(1e4 * d["ret"].mean(), 1)}


def market_rules(p, f_spy: pd.DataFrame) -> dict[str, tuple[pd.Series, int]]:
    c = p.close["SPY"]
    r = c.pct_change()
    v60 = r.rolling(60, min_periods=40).std().shift(1)
    z = r / v60
    above = c > c.rolling(200, min_periods=150).mean()
    out = {
        "spy_crash_buy_uptrend": ((z <= -2.5) & above, 1),
        "spy_crash_buy_any": ((z <= -2.5), 1),
        "spy_rip_fade": ((z >= 2.5), -1),
        "spy_rip_follow_downtrend": ((z >= 2.5) & ~above, 1),
    }
    mp = os.path.join(ROOT, "data", "macro_prices.csv.gz")
    if os.path.exists(mp):
        x = pd.read_csv(mp, parse_dates=["date"]).pivot_table(index="date", columns="ticker", values="close")
        x = x.reindex(c.index).ffill(limit=3)
        xr = x.pct_change()
        xz = xr / xr.rolling(60, min_periods=40).std().shift(1)
        # FX / bitcoin daily bars end after the US close: use them one session late (no look-ahead)
        for t in ("JPY=X", "BTC-USD", "DX-Y.NYB"):
            if t in xz:
                xz[t] = xz[t].shift(1)
        def z(t):
            return xz[t] if t in xz else pd.Series(np.nan, index=c.index)
        out.update({
            "yen_surge_long": (z("JPY=X") <= -2.5, 1),       # USDJPY falls = yen up (carry unwind)
            "yen_surge_short": (z("JPY=X") <= -2.5, -1),
            "yield_spike_short": (z("^TNX") >= 2.5, -1),
            "yield_drop_long": (z("^TNX") <= -2.5, 1),
            "oil_spike_short": (z("CL=F") >= 2.5, -1),
            "nvda_rip_follow": (z("NVDA") >= 2.5, 1),
            "nvda_drop_buy": (z("NVDA") <= -2.5, 1),
            "china_rip_follow": (z("KWEB") >= 2.5, 1),
            "dollar_spike_short": (z("DX-Y.NYB") >= 2.5, -1),
        })
    mpath = os.path.join(ROOT, "data", "macro_dates.csv")
    if os.path.exists(mpath):
        md = pd.read_csv(mpath, parse_dates=["date"])
        for kind in md["kind"].unique():
            days = pd.Series(False, index=c.index)
            days.loc[days.index.intersection(md.loc[md.kind == kind, "date"])] = True
            out[f"{kind}_day_follow"] = (days, 0)        # 0 = follow the day's sign
            out[f"{kind}_eve_long"] = (days.shift(-1).fillna(False).astype(bool), 1)
    return out


def market_trades(sig: pd.Series, side: int, p, hold: int, tick="SPY") -> pd.DataFrame:
    c, o = p.close[tick], p.open[tick]
    r = c.shift(-hold) / o.shift(-1) - 1
    day = c.pct_change()
    d = pd.DataFrame({"date": sig.index[sig.values]})
    d["ret_raw"] = r.reindex(d["date"]).values
    s = np.sign(day.reindex(d["date"]).values) if side == 0 else side
    d["ret"] = s * d["ret_raw"] - COST
    # judged against just holding: subtract the ticker's average `hold`-day return over the
    # same split (train or valid), otherwise any long QQQ rule "wins" from the market drift
    base = r.dropna()
    tr = base.loc[TRAIN[0]:TRAIN[1]].mean(); va = base.loc[VALID[0]:VALID[1]].mean()
    b = np.where(d["date"] <= pd.Timestamp(TRAIN[1]), tr, va)
    d["excess"] = d["ret"] - (s * b)
    d["ticker"] = tick
    return d.dropna()


def study():
    p = load_panel()
    f = features(p)
    member = membership(p).reindex(columns=f["gap"].columns, fill_value=False)
    earn = load_earnings(p)
    masks = stock_masks(f, member, earn)
    spy_c, spy_o = p.close["SPY"], p.open["SPY"]
    rows, passed = [], []
    for hold in (1, 5, 10, 20):
        r = fwd(p, hold)
        spy_r = spy_c.shift(-hold) / spy_o.shift(-1) - 1
        for name, m in masks.items():
            for side in (1, -1):
                df = trades(m, r, spy_r, side)
                tr, va = summarize(df, *TRAIN), summarize(df, *VALID)
                rows.append({"rule": name, "side": "long" if side > 0 else "short", "hold": hold,
                             **{f"tr_{k}": v for k, v in tr.items()},
                             **{f"va_{k}": v for k, v in va.items()}})
        for name, (sig, side) in market_rules(p, None).items():
            for tick in ("SPY", "QQQ", "SMH"):
                if tick not in p.close:
                    continue
                df = market_trades(sig.reindex(p.close.index).fillna(False), side, p, hold, tick)
                tr, va = summarize_mkt(df, *TRAIN), summarize_mkt(df, *VALID)
                rows.append({"rule": f"{name}:{tick}", "side": {1: "long", -1: "short", 0: "follow"}[side],
                             "hold": hold, **{f"tr_{k}": v for k, v in tr.items()},
                             **{f"va_{k}": v for k, v in va.items()}})
    res = pd.DataFrame(rows)
    res["status"] = res.apply(verdict, axis=1)
    os.makedirs(OUT_DIR, exist_ok=True)
    res.to_csv(os.path.join(OUT_DIR, "study.csv"), index=False)
    keep = res[res.status.isin(["validated", "probation"])]
    keep = keep.sort_values("tr_t_by_day", key=abs, ascending=False)
    with open(os.path.join(OUT_DIR, "rules.json"), "w") as fh:
        json.dump(keep.to_dict("records"), fh, indent=1, default=float)
    write_report(res, earn is not None)
    return res


def summarize_mkt(df, lo, hi):
    d = df[(df["date"] >= lo) & (df["date"] <= hi)]
    n = len(d)
    if n < 5:
        return {"n": n}
    t = d["excess"].mean() / (d["excess"].std(ddof=1) / np.sqrt(n))
    return {"n": n, "days": n, "mean_excess_bp": round(1e4 * d["excess"].mean(), 1),
            "median_excess_bp": round(1e4 * d["excess"].median(), 1),
            "hit": round(float((d["ret"] > 0).mean()), 3), "t_by_day": round(float(t), 2),
            "mean_raw_bp": round(1e4 * d["ret"].mean(), 1)}


def verdict(row) -> str:
    n = row.get("tr_n") or 0
    t = row.get("tr_t_by_day")
    market = ":" in row["rule"]
    need_n = 30 if market else MIN_TRADES
    gate = 2.5 if market else T_GATE
    if not n or n < need_n or t is None or pd.isna(t) or t < gate:
        return "fail"
    vm = row.get("va_mean_excess_bp")
    vn = row.get("va_n") or 0
    if vm is None or pd.isna(vm) or vn < (8 if market else 30):
        return "probation"
    return "validated" if vm > 0 else "fail_valid"


def write_report(res: pd.DataFrame, has_earn: bool):
    cols = ["rule", "side", "hold", "tr_n", "tr_mean_excess_bp", "tr_hit", "tr_t_by_day",
            "va_n", "va_mean_excess_bp", "va_hit", "va_t_by_day", "status"]
    top = res.sort_values("tr_t_by_day", ascending=False)
    lines = ["# 事件驱动研究", "",
             "自动生成（`python -m quantlab.events`）。只是模拟研究，不是投资建议。", "",
             "每笔：信号日收盘后决定，次日开盘进，持有 N 天收盘出，扣 10bp。股票规则看相对 SPY 的超额，"
             "大盘规则看相对“同期一直拿着”的超额（扣掉同期平均漂移）。t 值按日期聚类（同一天多只股票算一次）。训练 2010–2022 定生死"
             f"（股票 t≥{T_GATE}、≥{MIN_TRADES} 笔；大盘 t≥2.5、≥30 次），验证 2023–2026 定状态。", "",
             f"财报标签（SEC 8-K 2.02）：{'有' if has_earn else '还没有，等 GitHub Actions 下载'}。", "",
             "## 通过的规则", "",
             top[top.status.isin(["validated", "probation"])][cols].to_markdown(index=False) or "（无）", "",
             "## 训练期 t 最高的 25 条（含没通过的）", "",
             top[cols].head(25).to_markdown(index=False), "",
             "## 训练期 t 最低的 15 条（反向信号）", "",
             top[cols].tail(15).to_markdown(index=False), ""]
    with open(os.path.join(ROOT, "reports", "EVENTS.md"), "w") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", action="store_true")
    a = ap.parse_args()
    res = study()
    print(res[res.status != "fail"].sort_values("tr_t_by_day", ascending=False).head(40).to_string())
